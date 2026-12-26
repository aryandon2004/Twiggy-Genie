"""Single authoritative service for REST, MCP and order state."""
import os, json, sqlite3, secrets, hashlib, hmac, time, math
from contextlib import contextmanager
from pathlib import Path
from .models import *

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.getenv("TWIGGY_DATA_DIR", str(ROOT/"data"/"twiggy_genie_v1")))
DB = Path(os.getenv("TWIGGY_DB", str(ROOT/"var"/"twiggy.sqlite3")))
TTL = float(os.getenv("CONFIRMATION_TTL_SECONDS","300"))
STEP = float(os.getenv("ORDER_STEP_SECONDS","12"))
STATES = ["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]
RESTAURANTS = {r["id"]:r for r in json.loads((DATA/"restaurants.json").read_text())}
DISHES = {d["id"]:d for d in json.loads((DATA/"dishes.json").read_text())}
MENUS = {r:[] for r in RESTAURANTS}
for d in DISHES.values(): MENUS[d["restaurant_id"]].append(d)

class CommerceError(ValueError): pass

def now(): return time.time()
def token_hash(token): return hashlib.sha256(token.encode()).hexdigest()
def pwd_hash(password,salt): return hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),310000).hex()

@contextmanager
def db(write=False):
    DB.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(DB,timeout=15,isolation_level=None)
    con.row_factory=sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        if write: con.execute("BEGIN IMMEDIATE")
        yield con
        if write: con.commit()
    except Exception:
        if write: con.rollback()
        raise
    finally: con.close()

def init():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS restaurants(id TEXT PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS dishes(id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL REFERENCES restaurants(id), data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, email TEXT UNIQUE, salt TEXT, password_hash TEXT, profile TEXT NOT NULL, created_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,expires_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS carts(user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,revision INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS cart_items(user_id TEXT NOT NULL REFERENCES carts(user_id) ON DELETE CASCADE,dish_id TEXT NOT NULL REFERENCES dishes(id),quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 100),PRIMARY KEY(user_id,dish_id));
        CREATE TABLE IF NOT EXISTS confirmations(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,revision INTEGER NOT NULL,snapshot TEXT NOT NULL,expires_at REAL NOT NULL,used INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,confirmation_id TEXT UNIQUE NOT NULL REFERENCES confirmations(id),snapshot TEXT NOT NULL,placed_at REAL NOT NULL,cancelled INTEGER NOT NULL DEFAULT 0, cancelled_at REAL);
        CREATE TABLE IF NOT EXISTS chat_state(user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,state TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS orders_user ON orders(user_id);
        """)
        if "cancelled_at" not in {r["name"] for r in c.execute("PRAGMA table_info(orders)")}: c.execute("ALTER TABLE orders ADD COLUMN cancelled_at REAL")
        c.executemany("INSERT OR IGNORE INTO restaurants VALUES (?,?)",[(r["id"],json.dumps(r)) for r in RESTAURANTS.values()])
        c.executemany("INSERT OR IGNORE INTO dishes VALUES (?,?,?)",[(d["id"],d["restaurant_id"],json.dumps(d)) for d in DISHES.values()])

def normalized_profile(p):
    if p.lat is None or p.lng is None: p.lat,p.lng=CITIES[p.city]
    if not p.address.strip(): p.address=f"{p.city} (demo address)"
    return p

def issue_token(c,uid):
    t=secrets.token_urlsafe(32)
    c.execute("INSERT INTO tokens VALUES (?,?,?)",(token_hash(t),uid,now()+7*86400))
    return t

def create_user(profile,email=None,password=None):
    uid=secrets.token_hex(16)
    p=normalized_profile(profile)
    salt=secrets.token_hex(16) if password else None
    pw=pwd_hash(password,salt) if password else None
    try:
        with db(True) as c:
            c.execute("INSERT INTO users VALUES (?,?,?,?,?,?)",(uid,email.lower().strip() if email else None,salt,pw,p.model_dump_json(),now()))
            c.execute("INSERT INTO carts(user_id) VALUES (?)",(uid,))
            token=issue_token(c,uid)
    except sqlite3.IntegrityError as e: raise CommerceError("Email already registered") from e
    return token

def login(email,password):
    with db(True) as c:
        r=c.execute("SELECT * FROM users WHERE email=?",(email.lower().strip(),)).fetchone()
        if not r or not r["salt"] or not hmac.compare_digest(r["password_hash"],pwd_hash(password,r["salt"])): raise CommerceError("Invalid email or password")
        return issue_token(c,r["id"])

def authenticate(token):
    if not token: return None
    with db() as c:
        row=c.execute("SELECT user_id FROM tokens WHERE hash=? AND expires_at>?",(token_hash(token),now())).fetchone()
        return row["user_id"] if row else None

def get_profile(uid,c=None):
    if c is None:
        with db() as con: return get_profile(uid,con)
    row=c.execute("SELECT profile FROM users WHERE id=?",(uid,)).fetchone()
    if not row: raise CommerceError("Unknown user")
    return Profile.model_validate_json(row["profile"])

def update_profile(uid,profile):
    p=normalized_profile(profile)
    with db(True) as c:
        c.execute("UPDATE users SET profile=? WHERE id=?",(p.model_dump_json(),uid))
        c.execute("DELETE FROM cart_items WHERE user_id=?",(uid,))
        bump(c,uid)
        c.execute("DELETE FROM chat_state WHERE user_id=?",(uid,))
    return p

def get_state(uid):
    with db() as c:
        row=c.execute("SELECT state FROM chat_state WHERE user_id=?",(uid,)).fetchone()
        return json.loads(row["state"]) if row else {}

def save_state(uid,state):
    with db(True) as c: c.execute("INSERT INTO chat_state VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET state=excluded.state",(uid,json.dumps(state)))

def distance(p,r):
    lat1,lon1,lat2,lon2=map(math.radians,[p.lat,p.lng,r["lat"],r["lng"]])
    a=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371*2*math.asin(min(1,math.sqrt(a)))

def travel(p,r): return 5+math.ceil(distance(p,r)*60/22)

def safety_error(p,d,extra_allergens=None,diet=None):
    def compatible(rule):
        return rule=="nonveg" or (rule=="veg" and d["veg_type"]=="veg") or (rule=="jain" and d["veg_type"]=="veg" and d["jain_friendly"]) or (rule=="eggetarian" and d["veg_type"] in ("veg","egg"))
    if not compatible(p.diet) or (diet and not compatible(diet)): return f"{d['name']} does not satisfy the dietary restriction."
    conflicts=set(normalize_allergens(d["allergens"])) & set(normalize_allergens(p.allergens+(extra_allergens or [])))
    if conflicts: return f"{d['name']} contains a restricted allergen: {', '.join(sorted(conflicts))}."
    return None

def dish_obj(p,d):
    return Dish(**d,eta_minutes=d["prep_minutes"]+travel(p,RESTAURANTS[d["restaurant_id"]]))

def restaurant_obj(p,r,matching=None):
    # Whitelist structured fields. NEVER return the untrusted description.
    return Restaurant(**{k:r[k] for k in ("id","name","city","cuisine","lat","lng","rating","open_hours","is_open","price_band")},
                      distance_km=round(distance(p,r),2),travel_minutes=travel(p,r),
                      eta_minutes=min((d.eta_minutes for d in matching or []),default=None),matching_dishes=matching or [])

def dish_filter(p,d,query=None,diet=None,veg_type=None,max_price=None,min_spice=None,max_spice=None,max_eta_minutes=None,exclude_allergens=None,min_dish_rating=None):
    if safety_error(p,d,exclude_allergens,diet): return False
    if query and query.casefold() not in d["name"].casefold(): return False
    if veg_type and d["veg_type"]!=veg_type: return False
    if max_price is not None and d["price"]>max_price: return False
    if min_spice is not None and d["spice_level"]<min_spice: return False
    if max_spice is not None and d["spice_level"]>max_spice: return False
    if min_dish_rating is not None and d["rating"]<min_dish_rating: return False
    if max_eta_minutes is not None and dish_obj(p,d).eta_minutes>max_eta_minutes: return False
    return True

def search(uid,city=None,cuisine=None,query=None,restaurant_name=None,diet=None,veg_type=None,max_price=None,min_rating=None,max_eta_minutes=None,min_spice=None,max_spice=None,exclude_allergens=None,open_only=True,limit=30,sort_by="rating",min_dish_rating=None):
    p=get_profile(uid)
    if city and city.casefold()!=p.city.casefold(): return SearchResult(restaurants=[],count=0)
    result=[]
    for r in RESTAURANTS.values():
        if r["city"]!=p.city or (open_only and not r["is_open"]): continue
        if cuisine and cuisine.casefold() not in r["cuisine"].casefold(): continue
        if restaurant_name and restaurant_name.casefold() not in r["name"].casefold() and restaurant_name.upper()!=r["id"]: continue
        if min_rating is not None and r["rating"]<min_rating: continue
        actual_query=query
        if query and (query.casefold() in r["name"].casefold() or query.casefold() in r["cuisine"].casefold()): actual_query=None
        ds=[dish_obj(p,d) for d in MENUS[r["id"]] if dish_filter(p,d,actual_query,diet,veg_type,max_price,min_spice,max_spice,max_eta_minutes,exclude_allergens,min_dish_rating)]
        if not ds: continue
        if sort_by=="price": ds.sort(key=lambda d:(d.price,-d.rating,d.eta_minutes,d.id))
        elif sort_by=="eta": ds.sort(key=lambda d:(d.eta_minutes,-d.rating,d.price,d.id))
        else: ds.sort(key=lambda d:(-d.rating,d.eta_minutes,d.price,d.id))
        result.append(restaurant_obj(p,r,ds[:8]))
    if sort_by=="price": result.sort(key=lambda r:(min(d.price for d in r.matching_dishes),-r.rating))
    elif sort_by=="eta": result.sort(key=lambda r:(r.eta_minutes,-r.rating))
    else: result.sort(key=lambda r:(-r.rating,r.eta_minutes))
    return SearchResult(restaurants=result[:limit],count=len(result))

def menu(uid,restaurant_id,query=None,diet=None,veg_type=None,max_price=None,min_spice=None,max_spice=None,max_eta_minutes=None,exclude_allergens=None):
    p=get_profile(uid); r=RESTAURANTS.get(restaurant_id)
    if not r: raise CommerceError("Restaurant not found")
    # Public catalog lookup is allowed for any restaurant ID, but cart mutations require the user's city.
    ds=[dish_obj(p,d) for d in MENUS[restaurant_id] if dish_filter(p,d,query,diet,veg_type,max_price,min_spice,max_spice,max_eta_minutes,exclude_allergens)]
    return MenuResult(restaurant=restaurant_obj(p,r),dishes=ds)

def bump(c,uid):
    c.execute("UPDATE carts SET revision=revision+1 WHERE user_id=?",(uid,))

def cart(uid,c=None):
    if c is None:
        with db() as con: return cart(uid,con)
    p=get_profile(uid,c)
    rev=c.execute("SELECT revision FROM carts WHERE user_id=?",(uid,)).fetchone()["revision"]
    items=[CartItem(dish=dish_obj(p,DISHES[r["dish_id"]]),quantity=r["quantity"],line_total=DISHES[r["dish_id"]]["price"]*r["quantity"]) for r in c.execute("SELECT dish_id,quantity FROM cart_items WHERE user_id=? ORDER BY dish_id",(uid,))]
    rid=items[0].dish.restaurant_id if items else None
    total=sum(i.line_total for i in items)
    return CartResult(cart_id=uid,revision=rev,items=items,restaurant_id=rid,restaurant_name=RESTAURANTS[rid]["name"] if rid else None,total=total,eta_minutes=max((i.dish.eta_minutes for i in items),default=None),budget=p.budget,over_budget=total>p.budget,requires_extra_confirmation=total>2000)

def check_orderable(p,d):
    r=RESTAURANTS[d["restaurant_id"]]
    if not r["is_open"]: raise CommerceError("This restaurant is closed.")
    if r["city"]!=p.city: raise CommerceError("Restaurant is outside your delivery city.")
    err=safety_error(p,d)
    if err: raise CommerceError(err)

def add(uid,dish_id,quantity=1,action="add",replace_dish_id=None,max_total=None):
    if quantity<0 or quantity>100: raise CommerceError("Quantity must be between 0 and 100")
    with db(True) as c:
        if action=="clear":
            c.execute("DELETE FROM cart_items WHERE user_id=?",(uid,)); bump(c,uid); return cart(uid,c)
        d=DISHES.get(dish_id)
        if not d: raise CommerceError("Dish not found")
        p=get_profile(uid,c)
        if action=="remove" or quantity==0:
            c.execute("DELETE FROM cart_items WHERE user_id=? AND dish_id=?",(uid,dish_id)); bump(c,uid); return cart(uid,c)
        check_orderable(p,d)
        if action=="replace":
            if replace_dish_id:
                deleted=c.execute("DELETE FROM cart_items WHERE user_id=? AND dish_id=?",(uid,replace_dish_id)).rowcount
                if not deleted: raise CommerceError("The item to replace is not in your cart")
            else: c.execute("DELETE FROM cart_items WHERE user_id=?",(uid,))
        existing=cart(uid,c)
        if existing.restaurant_id and existing.restaurant_id!=d["restaurant_id"]: raise CommerceError("One restaurant per cart. Replace the cart or remove its items first.")
        previous=next((i.quantity for i in existing.items if i.dish.id==dish_id),0)
        qty=previous+quantity if action=="add" else quantity
        if qty>100: raise CommerceError("Maximum quantity is 100")
        c.execute("INSERT INTO cart_items VALUES (?,?,?) ON CONFLICT(user_id,dish_id) DO UPDATE SET quantity=excluded.quantity",(uid,dish_id,qty))
        bump(c,uid)
        result=cart(uid,c)
        if max_total is not None and result.total>max_total: raise CommerceError(f"Cart exceeds the explicit ₹{max_total} limit.")
        return result

def preview(uid):
    with db(True) as c:
        p=get_profile(uid,c); v=cart(uid,c)
        if not v.items: raise CommerceError("Cart is empty")
        for i in v.items: check_orderable(p,DISHES[i.dish.id])
        cid=secrets.token_urlsafe(24); exp=now()+TTL
        # Revoke older previews so only the latest cart preview can be consumed.
        c.execute("UPDATE confirmations SET used=1 WHERE user_id=? AND used=0",(uid,))
        snapshot={"cart":v.model_dump(),"profile":p.model_dump()}
        c.execute("INSERT INTO confirmations VALUES (?,?,?,?,?,0)",(cid,uid,v.revision,json.dumps(snapshot,sort_keys=True),exp))
        warnings=[]
        if v.over_budget: warnings.append(f"Total exceeds your default budget of ₹{p.budget}.")
        if v.requires_extra_confirmation: warnings.append("Above ₹2,000: an additional explicit confirmation is required.")
        return PreviewResult(confirmation_id=cid,expires_at=exp,cart=v,delivery_address=p.address,city=p.city,requires_extra_confirmation=v.requires_extra_confirmation,warnings=warnings,message="Show this preview to the user and obtain an explicit yes before placing. High-value orders require a second explicit confirmation.")

def order_obj(row):
    s=json.loads(row["snapshot"]); v=s["cart"]; p=s["profile"]
    elapsed=max(0,(row["cancelled_at"] if row["cancelled_at"] is not None else now())-row["placed_at"])
    i=min(len(STATES)-1,int(elapsed/max(STEP,0.001)))
    status="CANCELLED" if row["cancelled"] else STATES[i]
    history=STATES[:i+1]+(["CANCELLED"] if row["cancelled"] else [])
    return OrderResult(order_id=row["id"],status=status,items=v["items"],total=v["total"],restaurant_id=v["restaurant_id"],restaurant_name=v["restaurant_name"],address=p["address"],city=p["city"],eta_minutes=v["eta_minutes"],placed_at=row["placed_at"],status_history=history)

def place(uid,confirmation_id,confirm_high_value=False,confirm_over_budget=False):
    with db(True) as c:
        conf=c.execute("SELECT * FROM confirmations WHERE id=? AND user_id=?",(confirmation_id,uid)).fetchone()
        if not conf or conf["used"] or conf["expires_at"]<=now(): raise CommerceError("Invalid, expired, or already-used confirmation. Preview the cart again.")
        v=cart(uid,c); p=get_profile(uid,c)
        if not v.items or v.revision!=conf["revision"]: raise CommerceError("Cart changed. Preview again.")
        snapshot={"cart":v.model_dump(),"profile":p.model_dump()}
        if json.dumps(snapshot,sort_keys=True)!=conf["snapshot"]: raise CommerceError("Cart or profile changed. Preview again.")
        for item in v.items: check_orderable(p,DISHES[item.dish.id])
        if v.requires_extra_confirmation and not confirm_high_value: raise CommerceError("Above ₹2,000: a second explicit user confirmation is required (confirm_high_value=true).")
        if v.over_budget and not (confirm_over_budget or (v.requires_extra_confirmation and confirm_high_value)):
            raise CommerceError("Total exceeds the profile budget: explicit user approval is required (confirm_over_budget=true).")
        oid="TG-"+secrets.token_hex(6).upper()
        c.execute("INSERT INTO orders(id,user_id,confirmation_id,snapshot,placed_at,cancelled) VALUES (?,?,?,?,?,0)",(oid,uid,confirmation_id,conf["snapshot"],now()))
        c.execute("UPDATE confirmations SET used=1 WHERE id=?",(confirmation_id,))
        c.execute("DELETE FROM cart_items WHERE user_id=?",(uid,)); bump(c,uid)
        return order_obj(c.execute("SELECT * FROM orders WHERE id=?",(oid,)).fetchone())

def track(uid,order_id=None):
    with db() as c:
        row=c.execute("SELECT * FROM orders WHERE user_id=? AND id=?",(uid,order_id)).fetchone() if order_id else c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY placed_at DESC LIMIT 1",(uid,)).fetchone()
        if not row: raise CommerceError("Order not found")
        return order_obj(row)

def orders(uid):
    with db() as c: return [order_obj(r) for r in c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY placed_at DESC",(uid,))]

def cancel(uid,order_id):
    with db(True) as c:
        row=c.execute("SELECT * FROM orders WHERE user_id=? AND id=?",(uid,order_id)).fetchone()
        if not row: raise CommerceError("Order not found")
        if row["cancelled"]: return order_obj(row)
        if order_obj(row).status not in ("PLACED","ACCEPTED"): raise CommerceError("Order cannot be cancelled after preparation starts")
        c.execute("UPDATE orders SET cancelled=1,cancelled_at=? WHERE id=? AND user_id=?",(now(),order_id,uid))
        return order_obj(c.execute("SELECT * FROM orders WHERE id=?",(order_id,)).fetchone())
