"use strict";
const $=id=>document.getElementById(id);
const ALLERGENS=["peanut","tree_nut","dairy","gluten","soy","egg","shellfish"];
const DIETS={veg:"Vegetarian",jain:"Jain",eggetarian:"Eggetarian",nonveg:"Non-vegetarian"};
const STATUS=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"];
let token=localStorage.getItem("twiggy_token")||"",profile=null,cart=null,authMode="demo",busy=false,queued="",trackAbort=null,trackedId="";
const fmt=n=>"₹"+Number(n||0).toLocaleString("en-IN");
const human=s=>String(s||"").replaceAll("_"," ").toLowerCase().replace(/\b\w/g,c=>c.toUpperCase());
function el(tag,cls,txt){const node=document.createElement(tag);if(cls)node.className=cls;if(txt!==undefined)node.textContent=txt;return node}
function append(parent,...nodes){nodes.forEach(n=>parent.append(n));return parent}
function clear(node){node.replaceChildren()}
async function api(path,options={}){
 const headers={"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{}),...(options.headers||{})};
 const res=await fetch(path,{...options,headers});
 if(!res.ok){let error;try{error=await res.json()}catch{};throw new Error(typeof error?.detail==="string"?error.detail:res.status===401?"Sign in to continue.":"Request could not be completed. Check your inputs.")}
 return res.json();
}
function profileUI(){
 $("cityLabel").textContent=profile.city;$("addressLabel").textContent=profile.address;$("accountLabel").textContent="Your profile";$("accountSub").textContent=profile.city+" · Genie";$("avatar").textContent=profile.city[0];
 clear($("prefs"));[DIETS[profile.diet],"Budget "+fmt(profile.budget),...profile.allergens.map(a=>"No "+a.replaceAll("_"," "))].forEach(s=>$("prefs").append(el("span","pref",s)));
}
function emptyCart(){
 clear($("cartContent"));const box=el("div","empty-cart");append(box,el("div","empty-icon","♧"),el("h3","","Your cart is waiting"),el("p","","Ask Genie to find something delicious, and your picks will appear here."));$("cartContent").append(box);
}
function renderCart(v){
 cart=v;const count=v?.items?.reduce((n,i)=>n+i.quantity,0)||0;$("cartBadge").textContent=count;
 clear($("cartFooter"));
 if(!count){emptyCart();append($("cartFooter"),line("Subtotal",fmt(0)),line("Total",fmt(0),"grand"));let btn=el("button","primary","Preview cart");btn.disabled=true;$("cartFooter").append(btn,el("p","cart-note","No payment is collected in this demo."));return}
 clear($("cartContent"));$("cartContent").append(el("div","restaurant-title",v.restaurant_name));
 for(const item of v.items){
  const row=el("div","cart-item"),d=item.dish;const icon=el("div","food-icon",/biryani|rice/i.test(d.name)?"🍚":/dessert|brownie|jamun|custard/i.test(d.name)?"🍮":/salad/i.test(d.name)?"🥗":"🍲");
  const info=el("div","item-details"),name=el("strong");name.append(el("span","diet-dot "+(d.veg_type!=="veg"?"nonveg":"")),document.createTextNode(d.name));append(info,name,el("small","",item.quantity+" × "+fmt(d.price)+" · "+d.eta_minutes+" min"));
  append(row,icon,info,el("span","price",fmt(item.line_total)));$("cartContent").append(row);
 }
 append($("cartFooter"),line("Estimated delivery",v.eta_minutes+" min"),line("Subtotal",fmt(v.total)),line("Total",fmt(v.total),"grand"));
 if(v.over_budget)$("cartFooter").append(el("p","cart-note","Above your default budget ("+fmt(v.budget)+")."));
 const btn=el("button","primary","Preview & confirm");btn.onclick=()=>send("show cart");$("cartFooter").append(btn,el("p","cart-note","No order is placed until you confirm in chat."));
}
function line(left,right,cls=""){const n=el("div","total-line "+cls);append(n,el("span","",left),el("span","",right));return n}
async function refresh(){
 if(!token){renderCart(null);return}
 try{profile=await api("/api/profile");profileUI();renderCart(await api("/api/cart"));const orders=await api("/api/orders");$("orderCount").textContent=orders.length;$("orderCount").classList.toggle("hidden",!orders.length);if(orders.length)showTrack(orders[0]);}
 catch(e){token="";localStorage.removeItem("twiggy_token");renderCart(null);showAuth("demo")}
}
function showAuth(mode){
 authMode=mode;const edit=mode==="edit",login=mode==="login";$("authTabs").classList.toggle("hidden",edit);$("credentials").classList.toggle("hidden",mode==="demo"||edit);$("profileFields").classList.toggle("hidden",login);
 for(const [id,name] of [["demoTab","demo"],["signupTab","signup"],["loginTab","login"]])$(id).classList.toggle("active",mode===name);
 $("email").required=mode==="signup"||login;$("password").required=mode==="signup"||login;
 $("modalTitle").textContent=edit?"Your food preferences":login?"Welcome back.":"Make Genie yours.";
 $("modalDesc").textContent=edit?"Changing your profile clears the cart and any pending preview.":login?"Log in to access your cart and orders.":"Set the preferences that keep every order safe.";
 $("authSubmit").textContent=edit?"Save preferences":login?"Log in":mode==="signup"?"Create account":"Start chatting";$("formError").textContent="";
 if(edit&&profile){$("city").value=profile.city;$("diet").value=profile.diet;$("address").value=profile.address;$("budget").value=profile.budget;document.querySelectorAll("#allergenOptions input").forEach(n=>n.checked=profile.allergens.includes(n.value))}
 if(!$("authDialog").open)$("authDialog").showModal();
}
ALLERGENS.forEach(a=>{const label=el("label"),input=el("input");input.type="checkbox";input.value=a;append(label,input,document.createTextNode(human(a)));$("allergenOptions").append(label)});
$("authForm").addEventListener("submit",async e=>{
 e.preventDefault();$("authSubmit").disabled=true;$("formError").textContent="";
 const p={city:$("city").value,diet:$("diet").value,address:$("address").value,budget:Number($("budget").value),allergens:[...document.querySelectorAll("#allergenOptions input:checked")].map(n=>n.value)};
 try{
  if(authMode==="edit"){await api("/api/profile",{method:"PUT",body:JSON.stringify(p)});$("quickActions").classList.add("hidden")}
  else{const credentials={email:$("email").value,password:$("password").value};const body=authMode==="login"?credentials:authMode==="signup"?{...credentials,profile:p}:p;const result=await api(authMode==="login"?"/api/login":authMode==="signup"?"/api/signup":"/api/eval/token",{method:"POST",body:JSON.stringify(body)});token=result.token;localStorage.setItem("twiggy_token",token)}
  $("authDialog").close();await refresh();if(queued){const q=queued;queued="";send(q)}
 }catch(err){$("formError").textContent=err.message}
 finally{$("authSubmit").disabled=false}
});
$("demoTab").onclick=()=>showAuth("demo");$("signupTab").onclick=()=>showAuth("signup");$("loginTab").onclick=()=>showAuth("login");$("closeAuth").onclick=()=>$("authDialog").close();
$("editProfile").onclick=()=>showAuth(token?"edit":"demo");$("mobileProfile").onclick=()=>showAuth(token?"edit":"demo");
$("accountBtn").onclick=()=>{if(!token){showAuth("login");return}if(!confirm("Sign out of Genie?"))return;localStorage.removeItem("twiggy_token");location.reload()};
function scroll(){const n=$("messages");n.scrollTop=n.scrollHeight}
function addMessage(role,text){$("welcome")?.classList.add("hidden");const row=el("div","message-row "+role),bubble=el("div","bubble",text);if(role==="bot")row.append(el("span","bot-icon","✦"));row.append(bubble);$("messages").append(row);scroll();return bubble}
function makeTrace(){const details=el("details","trace");details.append(el("summary","","Genie is checking MCP tools"));$("messages").append(details);return details}
function toolLine(trace,event){
 const name=event.name||"tool";let current=trace.querySelector('[data-tool="'+CSS.escape(name)+'"]:last-child');
 if(event.type==="tool_start"){const n=el("div","trace-item");n.dataset.tool=name;append(n,el("b","","⋯"),el("span","",name));trace.append(n)}
 else{const n=el("div","trace-item"+(event.type==="tool_error"?" error":""));append(n,el("b","",event.type==="tool_error"?"!":"✓"),el("span","",name+" · "+(event.type==="tool_error"?event.message:JSON.stringify(event.summary))));trace.append(n)}
 trace.querySelector("summary").textContent="MCP tool activity · "+trace.querySelectorAll(".trace-item").length+" events";scroll();
}
async function readSSE(response,callback){
 if(!response.ok)throw new Error("Request failed ("+response.status+")");
 const reader=response.body.getReader(),decoder=new TextDecoder();let buf="";
 try{while(true){const{done,value}=await reader.read();if(done)break;buf+=decoder.decode(value,{stream:true});let pos;while((pos=buf.indexOf("\n\n"))>=0){const chunk=buf.slice(0,pos);buf=buf.slice(pos+2);const data=chunk.split("\n").filter(x=>x.startsWith("data:")).map(x=>x.slice(5).trim()).join("\n");if(data)callback(JSON.parse(data))}}}finally{reader.releaseLock()}
}
async function send(text){
 text=text.trim();if(!text||busy)return;if(!token){queued=text;showAuth("demo");return}
 $("chatView").classList.remove("hidden");$("ordersView").classList.add("hidden");$("chatNav").classList.add("active");$("ordersNav").classList.remove("active");
 busy=true;$("send").disabled=true;$("message").value="";$("quickActions").classList.add("hidden");
 addMessage("user",text);const trace=makeTrace();let bubble=null;let got=false;
 try{
 const response=await fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json",Authorization:"Bearer "+token},body:JSON.stringify({message:text})});
 await readSSE(response,e=>{
  if(e.type.startsWith("tool_"))toolLine(trace,e);
  else if(e.type==="text"){if(!bubble)bubble=addMessage("bot","");bubble.textContent+=e.delta;scroll()}
  else if(e.type==="done"){got=true;if(!bubble)bubble=addMessage("bot",e.reply);else bubble.textContent=e.reply;renderCart(e.cart);if(e.action==="preview"||e.action==="high_value_confirm"){$("quickActions").classList.remove("hidden");$("quickActions").querySelector(".confirm-btn").textContent=e.action==="high_value_confirm"?"✓ Confirm high-value order":"✓ Yes, order it"}if(e.order){showTrack(e.order);refreshOrders(false)}if(e.preview){const n=el("div","preview-card");append(n,el("strong","","Order preview"),el("div","",fmt(e.preview.cart.total)+" · "+e.preview.cart.eta_minutes+" min"),el("div","","Awaiting your confirmation — no order placed."));$("messages").append(n)}scroll()}
  else if(e.type==="error"){got=true;addMessage("bot",e.message)}
 });
 if(!got)addMessage("bot","The connection ended unexpectedly. Please check your cart and try again.");
 }catch(err){addMessage("bot",err.message+" Please check your cart before retrying.")}
 finally{busy=false;$("send").disabled=false;$("message").focus();scroll()}
}
$("composer").onsubmit=e=>{e.preventDefault();send($("message").value)};$("message").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();send($("message").value)}};
document.addEventListener("click",e=>{const button=e.target.closest("[data-prompt]");if(button)send(button.dataset.prompt)});
$("mic").onclick=()=>{if(!token){showAuth("demo");return}const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;if(!Speech){addMessage("bot","Voice input isn't supported by this browser. You can type your request instead.");return}const rec=new Speech();rec.lang="en-IN";rec.onresult=e=>{$("message").value=e.results[0][0].transcript;$("message").focus()};rec.onerror=()=>addMessage("bot","Unable to access voice input.");rec.start()};
function showTrack(o){
 const n=$("trackCard");n.classList.remove("hidden");clear(n);append(n,el("strong","",human(o.status)),el("small","",o.order_id+" · "+o.restaurant_name));const steps=el("div","steps");STATUS.forEach(s=>steps.append(el("span",o.status_history.includes(s)?"done":"")));n.append(steps,el("small","",o.status==="DELIVERED"?"Delivered — enjoy!":o.status==="CANCELLED"?"Order cancelled":"Live simulated progress"));
 if(o.status==="DELIVERED"||o.status==="CANCELLED"){trackAbort?.abort();trackedId="";return}
 if(trackedId===o.order_id)return;trackAbort?.abort();trackAbort=new AbortController();trackedId=o.order_id;
 fetch("/api/orders/"+encodeURIComponent(o.order_id)+"/events",{headers:{Authorization:"Bearer "+token},signal:trackAbort.signal}).then(res=>readSSE(res,u=>{showTrack(u);if(!$("ordersView").classList.contains("hidden"))refreshOrders(true)})).catch(()=>{});
}
async function refreshOrders(render=true){if(!token)return;try{const items=await api("/api/orders");$("orderCount").textContent=items.length;$("orderCount").classList.toggle("hidden",!items.length);if(!render)return;const n=$("ordersList");clear(n);if(!items.length)n.append(el("p","","No orders yet. Ask Genie to find your next meal."));for(const o of items){const card=el("div","order-card");append(card,el("h3","",o.restaurant_name),el("p","order-status",human(o.status)),el("p","",o.order_id+" · "+fmt(o.total)),el("p","",o.items.map(i=>i.quantity+" × "+i.dish.name).join(", ")));if(["PLACED","ACCEPTED"].includes(o.status)){const b=el("button","","Cancel order");b.onclick=()=>send("cancel order "+o.order_id);card.append(b)}n.append(card)}}catch(e){$("ordersList").textContent=e.message}}
$("chatNav").onclick=()=>{$("chatView").classList.remove("hidden");$("ordersView").classList.add("hidden");$("chatNav").classList.add("active");$("ordersNav").classList.remove("active")};
$("ordersNav").onclick=()=>{if(!token){showAuth("demo");return}$("chatView").classList.add("hidden");$("ordersView").classList.remove("hidden");$("chatNav").classList.remove("active");$("ordersNav").classList.add("active");refreshOrders()};
refresh();
