from typing import Literal
from pydantic import BaseModel, Field, field_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
CITIES = {"Bengaluru": (12.9716,77.5946), "Mumbai": (19.0760,72.8777), "Delhi": (28.6139,77.2090), "Hyderabad": (17.3850,78.4867), "Chennai": (13.0827,80.2707), "Pune": (18.5204,73.8567)}
ALIASES = {"peanuts":"peanut","groundnut":"peanut","groundnuts":"peanut","nuts":"tree_nut","tree nuts":"tree_nut","tree_nuts":"tree_nut","milk":"dairy","lactose":"dairy","eggs":"egg","wheat":"gluten","prawns":"shellfish","shrimp":"shellfish","soya":"soy","soybean":"soy"}

def normalize_allergens(values: list[str]) -> list[str]:
    out = set()
    for raw in values:
        value = raw.strip().lower().replace("-", "_")
        if not value: continue
        if value == "nuts": out.update(["tree_nut", "peanut"])
        else: out.add(ALIASES.get(value, value.replace(" ", "_")))
    return sorted(out)

class Profile(BaseModel):
    diet: Diet = "veg"
    allergens: list[str] = Field(default_factory=list, max_length=30)
    city: str = "Bengaluru"
    budget: int = Field(default=500, ge=1, le=100000)
    address: str = Field(default="", max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    @field_validator("city")
    @classmethod
    def city_valid(cls,v):
        aliases = {"bangalore":"Bengaluru","new delhi":"Delhi","bombay":"Mumbai"}
        city = aliases.get(v.strip().lower(), next((c for c in CITIES if c.lower()==v.strip().lower()), None))
        if city is None: raise ValueError("Choose one of the six supported cities")
        return city
    @field_validator("allergens")
    @classmethod
    def allergen_valid(cls,v): return normalize_allergens(v)

class Signup(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    profile: Profile

class Login(BaseModel):
    email: str
    password: str

class Dish(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int

class Restaurant(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float
    travel_minutes: int
    eta_minutes: int | None = None
    matching_dishes: list[Dish] = Field(default_factory=list)

class SearchResult(BaseModel):
    restaurants: list[Restaurant]
    count: int

class MenuResult(BaseModel):
    restaurant: Restaurant
    dishes: list[Dish]

class CartItem(BaseModel):
    dish: Dish
    quantity: int
    line_total: int

class CartResult(BaseModel):
    cart_id: str
    revision: int
    items: list[CartItem]
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    total: int
    currency: str = "INR"
    eta_minutes: int | None = None
    budget: int
    over_budget: bool
    requires_extra_confirmation: bool

class PreviewResult(BaseModel):
    confirmation_id: str
    expires_at: float
    cart: CartResult
    delivery_address: str
    city: str
    requires_extra_confirmation: bool
    warnings: list[str]
    message: str

class OrderResult(BaseModel):
    order_id: str
    status: str
    items: list[CartItem]
    total: int
    currency: str = "INR"
    restaurant_id: str
    restaurant_name: str
    address: str
    city: str
    eta_minutes: int
    placed_at: float
    status_history: list[str]

class ChatRequest(BaseModel):
    message: str = Field(min_length=1,max_length=1500)
