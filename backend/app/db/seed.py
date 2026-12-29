import asyncio
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import (
    AuditLog,
    DailyMenu,
    EmployeePermission,
    IndividualMealConfig,
    MealPass,
    MealSchedule,
    MenuItem,
    Mess,
    MessChangeRequest,
    MessDocument,
    MessEmployee,
    MessPhoto,
    MessPolicy,
    MessStudent,
    Notification,
    Payment,
    PolicyAcceptance,
    Review,
    ReviewRatingHistory,
    Subscription,
    SubscriptionPlan,
    User,
)
from app.db.rls import set_rls_context
from app.db.session import AsyncSessionLocal
from app.services.mess_helpers import serialize_policy, today_ist

FOOD_PHOTOS = {
    "sai": "https://images.unsplash.com/photo-1546833999-b9f581a1996d?auto=format&fit=crop&w=900&q=80",
    "krishna": "https://images.unsplash.com/photo-1585937421612-70a008356fbe?auto=format&fit=crop&w=900&q=80",
    "om": "https://images.unsplash.com/photo-1631452180519-c014fe946bc7?auto=format&fit=crop&w=900&q=80",
    "royal": "https://images.unsplash.com/photo-1567188040759-fb8a883dc6d8?auto=format&fit=crop&w=900&q=80",
}


async def get_or_create_user(
    db: AsyncSession,
    *,
    role: str,
    full_name: str,
    email: str | None,
    mobile_number: str | None,
    username: str | None,
    password: str,
    city: str = "Shirpur",
    college_name: str | None = None,
) -> User:
    if email:
        existing = await db.scalar(select(User).where(User.email == email))
        if existing:
            return existing
    if username:
        existing = await db.scalar(select(User).where(User.username == username))
        if existing:
            return existing
    if mobile_number:
        existing = await db.scalar(select(User).where(User.mobile_number == mobile_number))
        if existing:
            return existing

    user = User(
        role=role,
        full_name=full_name,
        email=email,
        mobile_number=mobile_number,
        username=username,
        password_hash=hash_password(password),
        city=city,
        college_name=college_name,
        is_active=True,
        is_mobile_verified=True,
    )
    db.add(user)
    await db.flush()
    return user


async def seed_mess(
    db: AsyncSession,
    *,
    owner: User,
    admin: User,
    name: str,
    slug: str,
    category: str,
    registered_address: str,
    area: str,
    pincode: str,
    description: str,
    contact_phone: str,
    status: str,
    rating_avg: Decimal,
    rating_count: int,
    photo_url: str,
    slots_config: list[tuple[str, str, str, bool, Decimal, int | None, str | None]],
    menu_items_data: list[tuple[str, str, Decimal, str, str]],
    daily_menus_data: list[tuple[str, str, str]],
    plans_data: list[tuple[str, str, str, int, int | None, list[str], Decimal]],
    upi_id: str | None = None,
    upi_display_name: str | None = None,
) -> Mess:
    existing = await db.scalar(select(Mess).where(Mess.slug == slug))
    shirpur_geo = {
        "sai-mess": (Decimal("21.348900"), Decimal("74.880300"), "VEG"),
        "krishna-mess": (Decimal("21.352400"), Decimal("74.883200"), "VEG"),
        "om-mess": (Decimal("21.346200"), Decimal("74.877800"), "VEG"),
        "royal-mess": (Decimal("21.350100"), Decimal("74.874900"), "BOTH"),
    }
    def_lat, def_lng, def_diet = shirpur_geo.get(slug, (None, None, "VEG"))
    if existing:
        if upi_id and not existing.upi_id:
            existing.upi_id = upi_id
        if upi_display_name and not existing.upi_display_name:
            existing.upi_display_name = upi_display_name
        if existing.latitude is None and def_lat is not None:
            existing.latitude = def_lat
            existing.longitude = def_lng
        if not existing.diet_summary:
            existing.diet_summary = def_diet
        if slug == "sai-mess" and existing.plan_tier != "PRO":
            existing.plan_tier = "PRO"
            existing.billing_cycle = "YEARLY"
            existing.plan_started_at = datetime.now(timezone.utc)
            existing.plan_expires_at = datetime.now(timezone.utc) + timedelta(days=365)
        return existing

    is_demo_pro = slug == "sai-mess"
    mess = Mess(
        owner_id=owner.id,
        name=name,
        slug=slug,
        category=category,
        registered_address=registered_address,
        area=area,
        city="Shirpur",
        pincode=pincode,
        description=description,
        contact_phone=contact_phone,
        latitude=def_lat,
        longitude=def_lng,
        diet_summary=def_diet,
        upi_id=upi_id,
        upi_display_name=upi_display_name or name,
        ownership_info={"legal_owner": owner.full_name, "fssai_status": "Applied / Verified Local Kitchen"},
        status=status,
        is_open=True,
        is_listed=True,
        plan_tier="PRO" if is_demo_pro else "FREE",
        billing_cycle="YEARLY" if is_demo_pro else None,
        plan_started_at=datetime.now(timezone.utc) if is_demo_pro else None,
        plan_expires_at=(datetime.now(timezone.utc) + timedelta(days=365)) if is_demo_pro else None,
        available_slots=[s[0] for s in slots_config],
        rating_avg=rating_avg,
        rating_count=rating_count,
        approved_at=None,
        approved_by_id=admin.id if status == "APPROVED" else None,
    )
    if status == "APPROVED":
        mess.approved_at = datetime.now(timezone.utc)

    db.add(mess)
    await db.flush()

    db.add(MessPhoto(mess_id=mess.id, photo_url=photo_url, is_cover=True, caption=f"{name} Dining & Thali", sort_order=0))
    db.add(
        MessDocument(
            mess_id=mess.id,
            doc_type="FSSAI_AND_ID",
            file_name=f"{slug}-verification.pdf",
            file_url=f"/uploads/docs/{slug}-verification.pdf",
            uploaded_by_id=owner.id,
        )
    )

    for slot, start_t, end_t, ind_enabled, ind_price, daily_limit, cutoff in slots_config:
        db.add(MealSchedule(mess_id=mess.id, slot=slot, is_served=True, start_time=start_t, end_time=end_t))
        db.add(
            IndividualMealConfig(
                mess_id=mess.id,
                slot=slot,
                is_enabled=ind_enabled,
                price=ind_price,
                daily_limit=daily_limit,
                cutoff_time=cutoff,
            )
        )

    for item_name, item_desc, price, slot, diet in menu_items_data:
        db.add(
            MenuItem(
                mess_id=mess.id,
                name=item_name,
                description=item_desc,
                price=price,
                slot=slot,
                diet_type=diet,
                image_url=photo_url,
                is_available=True,
            )
        )

    today = today_ist()
    slot_timings = {s[0]: (s[1], s[2]) for s in slots_config}
    for slot, title, summary in daily_menus_data:
        sess_type = "MORNING" if slot == "BREAKFAST" else ("AFTERNOON" if slot == "LUNCH" else "EVENING")
        o_time, c_time = slot_timings.get(slot, ("08:00", "10:00") if slot == "BREAKFAST" else ("12:00", "14:30") if slot == "LUNCH" else ("19:30", "22:00"))
        db.add(
            DailyMenu(
                mess_id=mess.id,
                menu_date=today,
                slot=slot,
                session_type=sess_type,
                title=title,
                items_summary=summary,
                dishes_text=summary[:500],
                opening_time=o_time,
                closing_time=c_time,
                photo_url=None,
                menu_status="PUBLISHED",
                item_ids=[],
                is_published=True,
                is_active=True,
                updated_by_id=owner.id,
            )
        )

    for p_name, p_desc, p_type, dur, tot_meals, inc_slots, price in plans_data:
        db.add(
            SubscriptionPlan(
                mess_id=mess.id,
                name=p_name,
                description=p_desc,
                plan_type=p_type,
                duration_days=dur,
                total_meals=tot_meals,
                included_slots=inc_slots,
                price=price,
                is_active=True,
            )
        )

    db.add(
        MessPolicy(
            mess_id=mess.id,
            policy_type="INDIVIDUAL_MEAL",
            version_number=1,
            is_current=True,
            cancellation_allowed=True,
            cancellation_deadline_hours=2,
            refund_rule="FULL_REFUND",
            refund_percentage=100,
            carry_forward_allowed=False,
            pause_allowed=False,
            extension_allowed=False,
            custom_terms="Single meals can be cancelled up to 2 hours before meal slot opening for a 100% refund.",
            created_by_id=owner.id,
        )
    )
    db.add(
        MessPolicy(
            mess_id=mess.id,
            policy_type="SUBSCRIPTION",
            version_number=1,
            is_current=True,
            cancellation_allowed=True,
            cancellation_deadline_hours=48,
            refund_rule="PRO_RATA",
            refund_percentage=80,
            carry_forward_allowed=True,
            pause_allowed=True,
            extension_allowed=True,
            custom_terms="Pause meals at least 12 hours ahead. Remaining meals carry forward up to 7 days.",
            created_by_id=owner.id,
        )
    )

    db.add(
        AuditLog(
            mess_id=mess.id,
            actor_id=admin.id if status == "APPROVED" else owner.id,
            actor_role=admin.role if status == "APPROVED" else owner.role,
            actor_name=admin.full_name if status == "APPROVED" else owner.full_name,
            action="MESS_APPROVED" if status == "APPROVED" else "MESS_REGISTERED",
            entity_type="MESS",
            entity_id=str(mess.id),
            summary=f"{name} {'approved on Messora marketplace' if status == 'APPROVED' else 'submitted for approval'}",
        )
    )
    return mess


async def run_seed() -> None:
    settings = get_settings()
    if settings.is_production:
        raise RuntimeError(
            "Refusing to run development seed.py when APP_ENV=production. "
            "Use `python -m app.db.bootstrap_prod` for clean production bootstrap."
        )
    async with AsyncSessionLocal() as db:
        await set_rls_context(db, bypass=True)
        admin = await get_or_create_user(
            db,
            role="SUPER_ADMIN",
            full_name="Messora Super Admin",
            email="admin@messora.in",
            mobile_number="9000000001",
            username="superadmin",
            password="Admin@1234",
        )

        student = await get_or_create_user(
            db,
            role="STUDENT",
            full_name="Aarav Patil",
            email="student@messora.in",
            mobile_number="9823000101",
            username=None,
            password="Student@1234",
            city="Shirpur",
            college_name="SVKM NMIMS Shirpur",
        )

        sai_owner = await get_or_create_user(
            db,
            role="MESS_OWNER",
            full_name="Rajeshwar Mahajan",
            email="sai@messora.in",
            mobile_number="9823111001",
            username=None,
            password="Owner@1234",
        )
        krishna_owner = await get_or_create_user(
            db,
            role="MESS_OWNER",
            full_name="Sunita Chaudhari",
            email="krishna@messora.in",
            mobile_number="9823111002",
            username=None,
            password="Owner@1234",
        )
        om_owner = await get_or_create_user(
            db,
            role="MESS_OWNER",
            full_name="Prakash Deshmukh",
            email="om@messora.in",
            mobile_number="9823111003",
            username=None,
            password="Owner@1234",
        )
        royal_owner = await get_or_create_user(
            db,
            role="MESS_OWNER",
            full_name="Imran Shaikh",
            email="royal@messora.in",
            mobile_number="9823111004",
            username=None,
            password="Owner@1234",
        )

        sai_mess = await seed_mess(
            db,
            owner=sai_owner,
            admin=admin,
            name="Sai Mess",
            slug="sai-mess",
            category="COLLEGE",
            registered_address="Plot 14, Near SVKM Engineering Gate, Shirpur, Maharashtra",
            area="Near SVKM Gate",
            pincode="425405",
            description="Hygienic home-style Maharashtrian thalis, unlimited chapatis, and student-friendly meal packs right next to SVKM campus.",
            contact_phone="9823111001",
            status="APPROVED",
            rating_avg=Decimal("4.60"),
            rating_count=48,
            photo_url=FOOD_PHOTOS["sai"],
            slots_config=[
                ("BREAKFAST", "07:30", "10:00", True, Decimal("50.00"), 30, "09:45"),
                ("LUNCH", "12:00", "14:30", True, Decimal("80.00"), 45, "23:55"),
                ("DINNER", "19:30", "22:00", True, Decimal("70.00"), 40, "23:55"),
            ],
            menu_items_data=[
                ("Kanda Poha & Chai", "Fresh flattened rice with peanuts, lemon & ginger tea", Decimal("50.00"), "BREAKFAST", "VEG"),
                ("Special Maharashtrian Thali", "Paneer Masala, Dal Tadka, 4 Phulka, Jeera Rice, Papad & Gulab Jamun", Decimal("80.00"), "LUNCH", "VEG"),
                ("Pithla Bhakri Meal", "Traditional Khandeshi Pithla, 2 Jowar Bhakri, Thecha & Rice", Decimal("70.00"), "DINNER", "VEG"),
            ],
            daily_menus_data=[
                ("BREAKFAST", "Morning Poha & Upma", "Kanda Poha, Masala Chai, Banana"),
                ("LUNCH", "Paneer Butter Masala Thali", "Paneer Butter Masala, Dal Tadka, 4 Butter Chapati, Jeera Rice, Salad, Gulab Jamun"),
                ("DINNER", "Khandeshi Special Dinner", "Baingan Bhartha, Dal Fry, 3 Phulka, Steam Rice, Buttermilk"),
            ],
            plans_data=[
                ("Monthly Full Tiffin (Lunch + Dinner)", "30 days unlimited thali with Sunday sweet special", "CALENDAR", 30, None, ["LUNCH", "DINNER"], Decimal("2600.00")),
                ("30-Thali Flex Meal Pack", "Redeem any 30 Lunch or Dinner meals within 45 days", "MEAL_COUNT", 45, 30, ["LUNCH", "DINNER"], Decimal("2100.00")),
            ],
            upi_id="saimess@okicici",
            upi_display_name="Sai Mess Shirpur",
        )

        await seed_mess(
            db,
            owner=krishna_owner,
            admin=admin,
            name="Krishna Mess",
            slug="krishna-mess",
            category="PRIVATE_STUDENT",
            registered_address="Shop 4, Karwand Naka Road, Shirpur, Maharashtra",
            area="Karwand Naka",
            pincode="425405",
            description="Pure veg homestyle kitchen loved by hostelers around Karwand Naka with flexible single meals and monthly plans.",
            contact_phone="9823111002",
            status="APPROVED",
            rating_avg=Decimal("4.40"),
            rating_count=31,
            photo_url=FOOD_PHOTOS["krishna"],
            slots_config=[
                ("BREAKFAST", "07:45", "09:45", False, Decimal("45.00"), None, None),
                ("LUNCH", "12:15", "14:30", True, Decimal("75.00"), 35, "23:55"),
                ("DINNER", "19:30", "21:45", True, Decimal("65.00"), 35, "23:55"),
            ],
            menu_items_data=[
                ("Aloo Paratha Plate", "2 stuffed parathas with curd & pickle", Decimal("45.00"), "BREAKFAST", "VEG"),
                ("Deluxe Veg Thali", "Chole Masala, Aloo Gobi, 4 Roti, Rice & Boondi Raita", Decimal("75.00"), "LUNCH", "VEG"),
                ("Light Homestyle Dinner", "Moong Dal Khichdi, Kadhi, Papad & 2 Phulka", Decimal("65.00"), "DINNER", "VEG"),
            ],
            daily_menus_data=[
                ("LUNCH", "Chole & Aloo Gobi Thali", "Chole Masala, Aloo Gobi, 4 Roti, Rice, Boondi Raita"),
                ("DINNER", "Kadhi Khichdi Combo", "Gujarati Kadhi, Moong Dal Khichdi, 2 Phulka, Roasted Papad"),
            ],
            plans_data=[
                ("Monthly Two-Time Plan", "Daily Lunch & Dinner for 30 calendar days", "CALENDAR", 30, None, ["LUNCH", "DINNER"], Decimal("2400.00")),
                ("Breakfast + Lunch Saver", "30 days morning breakfast & afternoon thali", "CALENDAR", 30, None, ["BREAKFAST", "LUNCH"], Decimal("2200.00")),
            ],
            upi_id="krishnamess@okaxis",
            upi_display_name="Krishna Mess Shirpur",
        )

        await seed_mess(
            db,
            owner=om_owner,
            admin=admin,
            name="Om Mess",
            slug="om-mess",
            category="TRADITIONAL",
            registered_address="12 Main Road, Near Bus Stand, Shirpur, Maharashtra",
            area="Main Road",
            pincode="425405",
            description="Authentic Shirpur vegetarian dining hall serving fresh hot meals for students, staff, and visitors.",
            contact_phone="9823111003",
            status="APPROVED",
            rating_avg=Decimal("4.50"),
            rating_count=19,
            photo_url=FOOD_PHOTOS["om"],
            slots_config=[
                ("BREAKFAST", "08:00", "10:00", True, Decimal("50.00"), 20, "09:45"),
                ("LUNCH", "12:00", "14:45", True, Decimal("70.00"), 30, "23:55"),
                ("DINNER", "19:30", "22:00", True, Decimal("65.00"), 30, "23:55"),
            ],
            menu_items_data=[
                ("Sabudana Khichdi & Curd", "Light roasted peanut sabudana khichdi", Decimal("50.00"), "BREAKFAST", "VEG"),
                ("Classic Thali", "Matki Usal, Dry Bhaji, 4 Chapati, Dal-Rice, Pickle", Decimal("70.00"), "LUNCH", "VEG"),
                ("Evening Veg Thali", "Sev Bhaji, Toor Dal, 3 Chapati, Jeera Rice", Decimal("65.00"), "DINNER", "VEG"),
            ],
            daily_menus_data=[
                ("BREAKFAST", "Sabudana & Misal", "Sabudana Khichdi, Curd, Hot Tea"),
                ("LUNCH", "Matki Usal Thali", "Matki Usal, Methi Bhaji, 4 Chapati, Varhan Bhat"),
                ("DINNER", "Khandesh Sev Bhaji Thali", "Sev Bhaji, Toor Dal, 3 Chapati, Jeera Rice"),
            ],
            plans_data=[
                ("Monthly Pure Veg Thali", "30 days Lunch + Dinner subscription", "CALENDAR", 30, None, ["LUNCH", "DINNER"], Decimal("2300.00")),
            ],
            upi_id="ommess@ybl",
            upi_display_name="Om Mess Shirpur",
        )

        await seed_mess(
            db,
            owner=royal_owner,
            admin=admin,
            name="Royal Mess",
            slug="royal-mess",
            category="HOSTEL",
            registered_address="22 Nimzari Naka, Near Boys Hostel Lane, Shirpur, Maharashtra",
            area="Nimzari Naka",
            pincode="425405",
            description="Newly registered student mess offering North & Maharashtrian thalis near Nimzari Naka hostels.",
            contact_phone="9823111004",
            status="PENDING",
            rating_avg=Decimal("0.00"),
            rating_count=0,
            photo_url=FOOD_PHOTOS["royal"],
            slots_config=[
                ("BREAKFAST", "07:30", "09:30", True, Decimal("50.00"), 20, "09:15"),
                ("LUNCH", "12:00", "14:30", True, Decimal("80.00"), 30, "14:00"),
                ("DINNER", "19:30", "22:00", True, Decimal("75.00"), 30, "21:30"),
            ],
            menu_items_data=[
                ("Royal Veg Thali", "Dal Makhani, Mix Veg, 4 Butter Roti, Rice", Decimal("80.00"), "LUNCH", "VEG"),
            ],
            daily_menus_data=[],
            plans_data=[
                ("Hostel Monthly Plan", "30 days full meals", "CALENDAR", 30, None, ["LUNCH", "DINNER"], Decimal("2700.00")),
            ],
        )

        # Sample employee for Sai Mess
        emp_user = await get_or_create_user(
            db,
            role="MESS_EMPLOYEE",
            full_name="Mahesh Koli",
            email=None,
            mobile_number="9823222001",
            username="sai_manager",
            password="Staff@1234",
        )
        existing_emp = await db.scalar(select(MessEmployee).where(MessEmployee.user_id == emp_user.id))
        if not existing_emp:
            emp = MessEmployee(
                mess_id=sai_mess.id,
                user_id=emp_user.id,
                is_active=True,
                notes="Day shift dining & menu coordinator",
            )
            db.add(emp)
            await db.flush()
            for perm in ["MANAGE_MENU", "MANAGE_MEAL_PASSES", "MANAGE_STUDENTS"]:
                db.add(
                    EmployeePermission(
                        employee_id=emp.id,
                        mess_id=sai_mess.id,
                        permission=perm,
                        granted_by_id=sai_owner.id,
                    )
                )

        # Sample offline & linked students at Sai Mess
        existing_student_link = await db.scalar(
            select(MessStudent).where(
                MessStudent.mess_id == sai_mess.id, MessStudent.mobile_number == student.mobile_number
            )
        )
        if not existing_student_link:
            db.add(
                MessStudent(
                    mess_id=sai_mess.id,
                    user_id=student.id,
                    full_name=student.full_name,
                    mobile_number=student.mobile_number,
                    email=student.email,
                    plan_notes="Monthly Full Tiffin (Cash)",
                    enrollment_source="OFFLINE_ADDED",
                    status="ACTIVE",
                    added_by_id=sai_owner.id,
                )
            )
        existing_offline = await db.scalar(
            select(MessStudent).where(
                MessStudent.mess_id == sai_mess.id, MessStudent.mobile_number == "9823000999"
            )
        )
        if not existing_offline:
            db.add(
                MessStudent(
                    mess_id=sai_mess.id,
                    user_id=None,
                    full_name="Sneha Kulkarni",
                    mobile_number="9823000999",
                    email=None,
                    plan_notes="30-Thali Flex Meal Pack (Offline Register)",
                    enrollment_source="OFFLINE_ADDED",
                    status="ACTIVE",
                    notes="Joins on app next week — will auto-link via mobile",
                    added_by_id=sai_owner.id,
                )
            )

        # Sample PENDING sensitive change request for Super Admin queue
        existing_cr = await db.scalar(
            select(MessChangeRequest).where(
                MessChangeRequest.mess_id == sai_mess.id,
                MessChangeRequest.status == "PENDING",
            )
        )
        if not existing_cr:
            db.add(
                MessChangeRequest(
                    mess_id=sai_mess.id,
                    requested_by_id=sai_owner.id,
                    status="PENDING",
                    old_values={"registered_address": sai_mess.registered_address},
                    new_values={"registered_address": "Plot 14 & 15, Near SVKM Engineering Main Gate, Shirpur, Maharashtra"},
                    reason="Expanded adjacent dining hall (Plot 15) for extra seating capacity.",
                )
            )

        # Phase 4-6 Demo Data: 1 Active Subscription + Verified Payment + 1 SERVED Meal Pass + 1 Verified Review w/ Rating History
        existing_sub = await db.scalar(
            select(Subscription).where(Subscription.mess_id == sai_mess.id, Subscription.student_id == student.id)
        )
        if not existing_sub:
            sai_plan = await db.scalar(
                select(SubscriptionPlan).where(SubscriptionPlan.mess_id == sai_mess.id).order_by(SubscriptionPlan.created_at)
            )
            sai_sub_policy = await db.scalar(
                select(MessPolicy).where(
                    MessPolicy.mess_id == sai_mess.id,
                    MessPolicy.policy_type == "SUBSCRIPTION",
                    MessPolicy.is_current.is_(True),
                )
            )
            if sai_plan and sai_sub_policy:
                today = today_ist()
                acc = PolicyAcceptance(
                    user_id=student.id,
                    mess_id=sai_mess.id,
                    policy_id=sai_sub_policy.id,
                    policy_type="SUBSCRIPTION",
                    policy_version=sai_sub_policy.version_number,
                    policy_snapshot=serialize_policy(sai_sub_policy, sai_mess.name),
                )
                db.add(acc)
                await db.flush()

                now_utc = datetime.now(timezone.utc)
                sub = Subscription(
                    mess_id=sai_mess.id,
                    student_id=student.id,
                    plan_id=sai_plan.id,
                    policy_acceptance_id=acc.id,
                    request_status="APPROVED",
                    payment_status="PAID",
                    subscription_status="ACTIVE",
                    payment_method_choice="CASH",
                    plan_type=sai_plan.plan_type,
                    included_slots=list(sai_plan.included_slots or ["LUNCH", "DINNER"]),
                    amount_paise=int(round(float(sai_plan.price) * 100)),
                    preferred_start_date=today - timedelta(days=3),
                    start_date=today - timedelta(days=3),
                    end_date=today + timedelta(days=26),
                    total_meals=sai_plan.total_meals,
                    remaining_meals=sai_plan.total_meals,
                    approved_by_user_id=sai_owner.id,
                    approved_at=now_utc - timedelta(days=3),
                )
                db.add(sub)
                await db.flush()

                pay = Payment(
                    mess_id=sai_mess.id,
                    student_id=student.id,
                    target_type="SUBSCRIPTION",
                    target_id=sub.id,
                    amount_paise=sub.amount_paise,
                    method="CASH",
                    status="VERIFIED",
                    gateway_provider="NONE",
                    confirmed_by_user_id=sai_owner.id,
                    confirmed_by_role="MESS_OWNER",
                    receipt_number="MSR-2026-SEED01",
                    receipt_metadata={
                        "mess_name": sai_mess.name,
                        "mess_area": sai_mess.area,
                        "student_name": student.full_name,
                        "student_mobile": student.mobile_number,
                        "method": "CASH",
                        "amount_inr": round(sub.amount_paise / 100, 2),
                        "plan_name": sai_plan.name,
                        "confirmed_by_name": sai_owner.full_name,
                        "confirmed_by_role": "MESS_OWNER",
                        "confirmation_label": f"Cash payment confirmed by {sai_owner.full_name} (MESS_OWNER)",
                    },
                    verified_at=now_utc - timedelta(days=3),
                )
                db.add(pay)

                served_pass = MealPass(
                    mess_id=sai_mess.id,
                    student_id=student.id,
                    entitlement_type="SUBSCRIPTION",
                    subscription_id=sub.id,
                    meal_date=today - timedelta(days=1),
                    meal_slot="LUNCH",
                    status="SERVED",
                    pass_secret=secrets.token_hex(32),
                    fallback_code="482910",
                    verified_by_user_id=sai_owner.id,
                    verified_at=now_utc - timedelta(days=1, minutes=5),
                    served_by_user_id=sai_owner.id,
                    served_at=now_utc - timedelta(days=1),
                    expires_at=now_utc - timedelta(hours=20),
                )
                db.add(served_pass)
                await db.flush()

                rev = Review(
                    mess_id=sai_mess.id,
                    student_id=student.id,
                    first_verified_pass_id=served_pass.id,
                    overall_rating=Decimal("4.8"),
                    food_quality=5,
                    cleanliness=5,
                    service=4,
                    value_for_money=5,
                    comment="Fresh chapatis and paneer thali every afternoon. Clean dining tables and quick pass scan!",
                    suggestions="Keep Sunday sweet special on the menu!",
                    owner_reply="Thank you Aarav! Glad you enjoyed the Khandeshi thali.",
                    owner_replied_by_user_id=sai_owner.id,
                    owner_replied_at=now_utc - timedelta(hours=12),
                )
                db.add(rev)
                await db.flush()
                db.add(
                    ReviewRatingHistory(
                        review_id=rev.id,
                        mess_id=sai_mess.id,
                        student_id=student.id,
                        previous_ratings_json={
                            "overall_rating": 4.0,
                            "food_quality": 4,
                            "cleanliness": 4,
                            "service": 4,
                            "value_for_money": 4,
                        },
                        new_ratings_json={
                            "overall_rating": 4.8,
                            "food_quality": 5,
                            "cleanliness": 5,
                            "service": 4,
                            "value_for_money": 5,
                        },
                        update_explanation="Dining hall hygiene and chapati quality improved consistently over the week!",
                    )
                )
                sai_mess.rating_avg = Decimal("4.80")
                sai_mess.rating_count = 1
                sai_mess.rating_food_avg = Decimal("5.00")
                sai_mess.rating_cleanliness_avg = Decimal("5.00")
                sai_mess.rating_service_avg = Decimal("4.00")
                sai_mess.rating_value_avg = Decimal("5.00")

                db.add(
                    Notification(
                        recipient_user_id=student.id,
                        mess_id=sai_mess.id,
                        event_type="SUBSCRIPTION_ACTIVATED",
                        title="Sai Mess Subscription Active",
                        body="Your Monthly Full Tiffin at Sai Mess is active! Claim today's Digital Meal Pass anytime.",
                        action_url="/passes",
                    )
                )

        await db.commit()
        print("Messora seed completed successfully.")


if __name__ == "__main__":
    asyncio.run(run_seed())
