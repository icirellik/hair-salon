"""FastAPI app for the salon booking site."""
from __future__ import annotations

import calendar
import logging
from contextlib import asynccontextmanager
from datetime import date as date_cls

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import auth
import db
import slots

load_dotenv()
logger = logging.getLogger("salon")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")
templates.env.globals["money"] = lambda cents: f"${cents / 100:.0f}"
templates.env.globals["weekday_name"] = lambda iso: calendar.day_name[slots.parse_date(iso).weekday()]


# ---------------------------------------------------------------------------
# Customer routes
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(
        request, "index.html",
        {"stylists": db.list_stylists()},
    )


@app.get("/stylists/{stylist_id}", response_class=HTMLResponse)
def stylist_expanded(request: Request, stylist_id: int):
    stylist = db.get_stylist(stylist_id)
    if not stylist:
        raise HTTPException(404)
    return templates.TemplateResponse(
        request, "partials/stylist_card_expanded.html",
        {"stylist": stylist, "services": db.services_for_stylist(stylist_id)},
    )


@app.get("/stylists/{stylist_id}/collapsed", response_class=HTMLResponse)
def stylist_collapsed(request: Request, stylist_id: int):
    stylist = db.get_stylist(stylist_id)
    if not stylist:
        raise HTTPException(404)
    return templates.TemplateResponse(
        request, "partials/stylist_card.html", {"stylist": stylist},
    )


@app.get("/book/services", response_class=HTMLResponse)
def pick_service(request: Request, stylist_id: int):
    stylist = db.get_stylist(stylist_id)
    if not stylist:
        raise HTTPException(404)
    return templates.TemplateResponse(
        request, "partials/service_picker.html",
        {"stylist": stylist, "services": db.services_for_stylist(stylist_id)},
    )


@app.get("/book/widget", response_class=HTMLResponse)
def booking_widget(request: Request, stylist_id: int, service_id: int):
    stylist = db.get_stylist(stylist_id)
    service = db.get_service(service_id)
    if not stylist or not service:
        raise HTTPException(404)
    if not db.stylist_offers_service(stylist_id, service_id):
        raise HTTPException(400, "Stylist does not offer this service")
    return templates.TemplateResponse(
        request, "partials/booking_widget.html",
        {
            "stylist": stylist,
            "service": service,
            "default_date": _first_working_day(stylist).isoformat(),
            "today": date_cls.today().isoformat(),
        },
    )


def _first_working_day(stylist) -> date_cls:
    """Today if the stylist works today, else the next day they do."""
    d = date_cls.today()
    for _ in range(8):
        if slots.is_working_day(stylist, d) and not db.is_blacked_out(stylist["id"], d.isoformat()):
            return d
        d = date_cls.fromordinal(d.toordinal() + 1)
    return date_cls.today()


@app.get("/slots", response_class=HTMLResponse)
def get_slots(request: Request, stylist_id: int, service_id: int, date: str):
    stylist = db.get_stylist(stylist_id)
    service = db.get_service(service_id)
    if not stylist or not service:
        raise HTTPException(404)

    d = slots.parse_date(date)
    closed_reason = None
    if d < date_cls.today():
        closed_reason = "That date has already passed."
    elif not slots.is_working_day(stylist, d):
        closed_reason = f"{stylist['name']} is off on {calendar.day_name[d.weekday()]}s."
    elif db.is_blacked_out(stylist_id, date):
        closed_reason = f"{stylist['name']} is unavailable on this date."

    windows = [] if closed_reason else slots.available_windows(stylist_id, service_id, date)

    return templates.TemplateResponse(
        request, "partials/slots.html",
        {
            "stylist": stylist,
            "service": service,
            "date": date,
            "windows": windows,
            "closed_reason": closed_reason,
        },
    )


@app.get("/book/form", response_class=HTMLResponse)
def booking_form(request: Request, stylist_id: int, service_id: int, date: str, start: str):
    stylist = db.get_stylist(stylist_id)
    service = db.get_service(service_id)
    if not stylist or not service:
        raise HTTPException(404)
    return templates.TemplateResponse(
        request, "partials/booking_form.html",
        {
            "stylist": stylist,
            "service": service,
            "date": date,
            "start": start,
            "end": slots.end_time(start, service["duration_minutes"]),
            "error": None,
            "form": {},
        },
    )


@app.post("/book", response_class=HTMLResponse)
def submit_booking(
    request: Request,
    stylist_id: int = Form(...),
    service_id: int = Form(...),
    date: str = Form(...),
    start: str = Form(...),
    customer_name: str = Form(...),
    customer_phone: str = Form(...),
    customer_email: str = Form(""),
    notes: str = Form(""),
):
    stylist = db.get_stylist(stylist_id)
    service = db.get_service(service_id)
    if not stylist or not service:
        raise HTTPException(404)

    end = slots.end_time(start, service["duration_minutes"])
    try:
        db.create_appointment(
            stylist_id=stylist_id,
            service_id=service_id,
            date=date,
            start_time=start,
            end_time=end,
            customer_name=customer_name.strip(),
            customer_phone=customer_phone.strip(),
            customer_email=customer_email.strip() or None,
            notes=notes.strip(),
        )
    except db.SlotTakenError as exc:
        return templates.TemplateResponse(
            request, "partials/booking_form.html",
            {
                "stylist": stylist,
                "service": service,
                "date": date,
                "start": start,
                "end": end,
                "error": str(exc) or "That window is no longer available.",
                "form": {
                    "customer_name": customer_name,
                    "customer_phone": customer_phone,
                    "customer_email": customer_email,
                    "notes": notes,
                },
            },
            status_code=status.HTTP_409_CONFLICT,
        )

    if customer_email.strip():
        logger.info(
            "[fake email] To: %s — Booking confirmed: %s with %s on %s at %s (%s)",
            customer_email.strip(), service["name"], stylist["name"], date, start, end,
        )

    return templates.TemplateResponse(
        request, "partials/confirmation.html",
        {
            "stylist": stylist,
            "service": service,
            "date": date,
            "start": start,
            "end": end,
            "customer_name": customer_name,
            "customer_email": customer_email.strip() or None,
        },
    )


# ---------------------------------------------------------------------------
# Admin routes
# ---------------------------------------------------------------------------

def _require_admin(request: Request) -> None:
    if not auth.is_authenticated(request):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Login required")


@app.get("/admin", response_class=HTMLResponse)
def admin_home(request: Request):
    if not auth.is_authenticated(request):
        return templates.TemplateResponse(request, "admin_login.html", {"error": None})
    return templates.TemplateResponse(
        request, "admin.html",
        {
            "today": date_cls.today().isoformat(),
            "stylists": db.list_stylists(),
        },
    )


@app.post("/admin/login")
def admin_login(request: Request, password: str = Form(...)):
    if not auth.verify_password(password):
        return templates.TemplateResponse(
            request, "admin_login.html",
            {"error": "Wrong password."},
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    response = RedirectResponse("/admin", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        auth.COOKIE_NAME, auth.make_cookie_value(),
        max_age=auth.COOKIE_MAX_AGE, httponly=True, samesite="lax",
    )
    return response


@app.post("/admin/logout")
def admin_logout():
    response = RedirectResponse("/admin", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(auth.COOKIE_NAME)
    return response


@app.get("/admin/appointments", response_class=HTMLResponse)
def admin_appointments(
    request: Request,
    date: str,
    stylist_id: str = "",
    _: None = Depends(_require_admin),
):
    sid = int(stylist_id) if stylist_id.strip() else None
    return templates.TemplateResponse(
        request, "partials/appointments.html",
        {"date": date, "appointments": db.list_appointments(date, sid)},
    )


@app.delete("/admin/appointments/{appointment_id}")
def admin_delete(appointment_id: int, _: None = Depends(_require_admin)):
    db.delete_appointment(appointment_id)
    return Response(status_code=status.HTTP_200_OK)


@app.get("/admin/blackouts", response_class=HTMLResponse)
def admin_blackouts(request: Request, _: None = Depends(_require_admin)):
    return templates.TemplateResponse(
        request, "partials/blackouts.html",
        {
            "blackouts": db.list_blackouts(),
            "stylists": db.list_stylists(),
            "error": None,
            "form": {},
        },
    )


@app.post("/admin/blackouts", response_class=HTMLResponse)
def admin_blackouts_add(
    request: Request,
    stylist_id: int = Form(...),
    date: str = Form(...),
    reason: str = Form(""),
    _: None = Depends(_require_admin),
):
    error = None
    try:
        db.add_blackout(stylist_id, date, reason.strip() or None)
    except db.BlackoutExistsError:
        error = "That stylist is already blacked out on that date."

    return templates.TemplateResponse(
        request, "partials/blackouts.html",
        {
            "blackouts": db.list_blackouts(),
            "stylists": db.list_stylists(),
            "error": error,
            "form": {"stylist_id": stylist_id, "date": date, "reason": reason} if error else {},
        },
        status_code=status.HTTP_409_CONFLICT if error else 200,
    )


@app.delete("/admin/blackouts/{blackout_id}")
def admin_blackouts_delete(blackout_id: int, _: None = Depends(_require_admin)):
    db.delete_blackout(blackout_id)
    return Response(status_code=status.HTTP_200_OK)
