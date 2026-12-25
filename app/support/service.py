import json, logging, re
import httpx
from app.core.config import settings
from app.core.db import get_pool
from app.tracking.service import eta, rider_position, snapshot

FACTS = """SELECT o.status, o.paid_at, o.rider_id,
  EXTRACT(EPOCH FROM now()-(SELECT max(at) FROM order_events e
    WHERE e.order_id=o.id))::float8/60 AS mins
  FROM orders o WHERE o.id=$1"""

async def get_order_status(order_id):
    o = await get_pool().fetchrow(FACTS, order_id)
    s = await snapshot(order_id)
    secs = eta(s, await rider_position(s["rider_id"]))
    if not o["paid_at"]:
        secs = None
    return {"status": o["status"], "rider_assigned": bool(o["rider_id"]),
            "minutes_in_status": round(o["mins"]),
            "eta_minutes": None if secs is None else max(1, round(secs / 60))}

async def get_delay_reason(order_id):
    o = await get_pool().fetchrow(FACTS, order_id)
    st, m = o["status"], o["mins"]
    if st in ("DELIVERED", "CANCELLED"):
        code, text = st, "The order is closed."
    elif st == "PLACED" and not o["paid_at"]:
        code, text = "PAYMENT_PENDING", "We are waiting for payment confirmation."
    elif st == "PLACED" and m > 5:
        code, text = "RESTAURANT_NOT_ACCEPTED", "The restaurant has not accepted it yet."
    elif st == "ACCEPTED" and m > 20:
        code, text = "KITCHEN_SLOW", "The kitchen is taking longer than usual."
    elif st == "READY" and not o["rider_id"] and m > 2:
        code, text = "NO_RIDER_AVAILABLE", "The food is ready but no rider is free yet."
    elif st == "READY" and o["rider_id"] and m > 10:
        code, text = "PICKUP_DELAYED", "The assigned rider has not picked it up yet."
    elif st == "PICKED_UP" and m > 30:
        code, text = "SLOW_DELIVERY", "The trip is taking longer than usual."
    else:
        code, text = "ON_TIME", "No delay has been detected."
    return {"code": code, "explanation": text}

TOOLS = {"get_order_status": get_order_status, "get_delay_reason": get_delay_reason}
SPECS = [{"type": "function", "function": {
    "name": n, "description": f"{n.replace('_', ' ')} for the customer's order",
    "parameters": {"type": "object", "properties": {}}}} for n in TOOLS]

def contradicts(text, status):
    t = text.lower()
    return bool((re.search(r"\bdelivered\b", t) and status != "DELIVERED")
                or (re.search(r"cancell?ed", t) and status != "CANCELLED")
                or (re.search(r"picked[ -]up", t) and status not in ("PICKED_UP", "DELIVERED")))

async def ask_llm(question, order_id):
    msgs = [{"role": "system", "content":
            "You are Tomato's support agent. Answer only from tool results, in at "
             "most 2 sentences of plain text, no markdown. For 'why' or 'late' "
             "questions, give the delay explanation. Never guess a status, time or reason."},
            {"role": "user", "content": question}]
    
    used = []
    async with httpx.AsyncClient(base_url=settings.llm_base_url, timeout=10,
            headers={"Authorization": f"Bearer {settings.llm_api_key}"}) as h:
        async def chat(choice):
            r = await h.post("/chat/completions", json={
                "model": settings.llm_model, "messages": msgs,
                "tools": SPECS, "tool_choice": choice, "max_tokens": 800})
            r.raise_for_status()
            return r.json()["choices"][0]["message"]

        first = await chat("required")
        calls = first.get("tool_calls") or []
        have = {c["function"]["name"] for c in calls}
        calls += [{"id": f"srv_{n}", "type": "function",
                   "function": {"name": n, "arguments": "{}"}}
                  for n in TOOLS if n not in have]
        msgs.append({"role": "assistant", "content": first.get("content") or "",
                     "tool_calls": calls})
        for call in calls:
            name = call["function"]["name"]
            # the server picks the order; the model cannot ask about another one
            result = await TOOLS[name](order_id)
            used.append(name)
            msgs.append({"role": "tool", "tool_call_id": call["id"],
                         "content": json.dumps(result)})
        
        return (await chat("none"))["content"], used

async def answer(question, order_id):
    status = await get_order_status(order_id)
    reason = await get_delay_reason(order_id)
    text, used, source = None, list(TOOLS), "template"
    if settings.llm_api_key:
        try:
            reply, llm_used = await ask_llm(question, order_id)
            if reply and not contradicts(reply, status["status"]):
                text, used, source = reply, llm_used, "llm"
        except Exception:
            logging.exception("LLM failed; using template")
    if not text:
        text = (f"Your order status is {status['status'].replace('_', ' ')}. "
                f"{reason['explanation']}")
        if status["eta_minutes"]:
            text += f" Estimated arrival in about {status['eta_minutes']} minutes."
    return {"answer": text, "order_id": str(order_id), "status": status["status"],
            "delay_reason": reason["code"], "tool_calls": used, "source": source}