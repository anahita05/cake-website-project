from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from orders.models import Order, OrderItem
from orders.services import ORDER_STATUS_TRANSITIONS

User = get_user_model()

ORDERS = "/api/staff/orders/"


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class StaffOrderApiTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.staff = User.objects.create_user(
            username="staff",
            email="staff@example.com",
            password="Str0ng-Passw0rd!",
            is_staff=True,
            email_verified=True,
        )
        self.customer = User.objects.create_user(
            username="sara",
            email="sara@example.com",
            password="Str0ng-Passw0rd!",
        )
        self.other_customer = User.objects.create_user(
            username="ali",
            email="ali@example.com",
            password="Str0ng-Passw0rd!",
        )
        self.client.force_authenticate(user=self.staff)

    def create_order(self, *, user=None, when=None, **overrides):
        data = {
            "user": user or self.customer,
            "full_name": "Sara Ahmadi",
            "phone_number": "+1 555 0100",
            "city": "Tehran",
            "delivery_address": "Valiasr St, No. 12",
            "payment_method": "cash",
            "notes": "Please call on arrival",
            "total_price": Decimal("45.00"),
        }
        data.update(overrides)
        order = Order.objects.create(**data)
        if when is not None:
            Order.objects.filter(pk=order.pk).update(created_at=when)
            order.refresh_from_db()
        return order

    def detail_url(self, order_id):
        return f"{ORDERS}{order_id}/"

    def status_url(self, order_id):
        return f"{ORDERS}{order_id}/status/"

    def test_list_returns_all_customers_orders_newest_first(self):
        first = self.create_order(
            when=datetime(2026, 12, 1, 10, 0, tzinfo=dt_timezone.utc)
        )
        second = self.create_order(
            user=self.other_customer,
            full_name="Ali Rezaei",
            phone_number="+1 555 0199",
            when=datetime(2026, 12, 2, 10, 0, tzinfo=dt_timezone.utc),
        )
        third = self.create_order(
            when=datetime(2026, 12, 3, 10, 0, tzinfo=dt_timezone.utc)
        )

        res = self.client.get(ORDERS)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            set(res.data), {"count", "next", "previous", "results"}
        )
        self.assertEqual(res.data["count"], 3)
        self.assertEqual(
            [item["id"] for item in res.data["results"]],
            [third.id, second.id, first.id],
        )
        item = res.data["results"][0]
        self.assertIn("phone_number", item)
        self.assertIn("items_count", item)
        self.assertNotIn("delivery_address", item)
        self.assertNotIn("notes", item)

    def test_list_filters_by_status(self):
        waiting = self.create_order()
        confirmed = self.create_order(status="confirmed")
        self.create_order(status="delivered")

        res = self.client.get(ORDERS, {"status": "confirmed"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            [item["id"] for item in res.data["results"]], [confirmed.id]
        )
        self.assertNotIn(waiting.id, [item["id"] for item in res.data["results"]])

    def test_list_filters_by_search_name_phone_and_id(self):
        sara = self.create_order()
        ali = self.create_order(
            user=self.other_customer,
            full_name="Ali Rezaei",
            phone_number="+1 555 0199",
        )

        res = self.client.get(ORDERS, {"search": "sara"})
        self.assertEqual([i["id"] for i in res.data["results"]], [sara.id])

        res = self.client.get(ORDERS, {"search": "0199"})
        self.assertEqual([i["id"] for i in res.data["results"]], [ali.id])

        res = self.client.get(ORDERS, {"search": str(ali.id)})
        self.assertEqual([i["id"] for i in res.data["results"]], [ali.id])

    def test_list_filters_by_date_range(self):
        day1 = self.create_order(
            when=datetime(2026, 12, 1, 12, 0, tzinfo=dt_timezone.utc)
        )
        day2 = self.create_order(
            when=datetime(2026, 12, 2, 12, 0, tzinfo=dt_timezone.utc)
        )
        day3 = self.create_order(
            when=datetime(2026, 12, 3, 12, 0, tzinfo=dt_timezone.utc)
        )

        res = self.client.get(
            ORDERS, {"date_from": "2026-12-02", "date_to": "2026-12-02"}
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual([i["id"] for i in res.data["results"]], [day2.id])

        res = self.client.get(ORDERS, {"date_from": "2026-12-02"})
        self.assertEqual(
            [i["id"] for i in res.data["results"]], [day3.id, day2.id]
        )
        res = self.client.get(ORDERS, {"date_to": "2026-12-02"})
        self.assertEqual(
            [i["id"] for i in res.data["results"]], [day2.id, day1.id]
        )

    def test_list_rejects_invalid_filters(self):
        res = self.client.get(ORDERS, {"status": "shipped"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("status", res.data)

        res = self.client.get(ORDERS, {"date_from": "02-12-2026"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("date_from", res.data)

        res = self.client.get(ORDERS, {"date_to": "nope"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("date_to", res.data)

        res = self.client.get(
            ORDERS, {"date_from": "2026-12-03", "date_to": "2026-12-01"}
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("date_to", res.data)

    def test_list_is_paginated(self):
        for index in range(3):
            self.create_order(full_name=f"Customer {index}")

        res = self.client.get(ORDERS, {"page_size": 2})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["count"], 3)
        self.assertEqual(len(res.data["results"]), 2)
        self.assertIsNotNone(res.data["next"])

    def test_detail_includes_items_customer_and_allowed_statuses(self):
        order = self.create_order(status="confirmed")
        OrderItem.objects.create(
            order=order,
            product=None,
            product_name="Chocolate Dream",
            price_at_purchase=Decimal("24.50"),
            old_price_at_purchase=Decimal("30.00"),
            quantity=2,
        )
        OrderItem.objects.create(
            order=order,
            product=None,
            product_name="Vanilla Cloud",
            price_at_purchase=Decimal("18.00"),
            quantity=1,
        )

        res = self.client.get(self.detail_url(order.id))
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["id"], order.id)
        self.assertEqual(res.data["delivery_address"], "Valiasr St, No. 12")
        self.assertEqual(res.data["customer_id"], str(self.customer.id))
        self.assertEqual(res.data["customer_email"], "sara@example.com")
        self.assertEqual(len(res.data["items"]), 2)
        self.assertEqual(
            res.data["allowed_next_statuses"], ["preparing", "canceled"]
        )

    def test_detail_unknown_order_is_404(self):
        res = self.client.get(self.detail_url(999999))
        self.assertEqual(res.status_code, 404)

    def test_every_transition_pair_and_allowed_next_statuses(self):
        all_statuses = [choice[0] for choice in Order.STATUS_CHOICES]
        for current_status in all_statuses:
            allowed = ORDER_STATUS_TRANSITIONS[current_status]
            for new_status in all_statuses:
                order = self.create_order(status=current_status)
                res = self.client.patch(
                    self.status_url(order.id),
                    {"status": new_status},
                    format="json",
                )
                order.refresh_from_db()
                if new_status in allowed:
                    self.assertEqual(
                        res.status_code,
                        200,
                        (current_status, new_status, res.data),
                    )
                    self.assertEqual(order.status, new_status)
                    self.assertEqual(
                        res.data["allowed_next_statuses"],
                        list(ORDER_STATUS_TRANSITIONS[new_status]),
                    )
                else:
                    self.assertEqual(
                        res.status_code,
                        409,
                        (current_status, new_status, res.data),
                    )
                    self.assertEqual(order.status, current_status)
                    self.assertEqual(
                        res.data["allowed_next_statuses"],
                        list(allowed),
                    )
                    self.assertIn("error", res.data)

    def test_status_update_rejects_invalid_status_value(self):
        order = self.create_order()
        res = self.client.patch(
            self.status_url(order.id), {"status": "shipped"}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("status", res.data)
        order.refresh_from_db()
        self.assertEqual(order.status, "waiting_for_approval")

    def test_status_update_unknown_order_is_404(self):
        res = self.client.patch(
            self.status_url(999999), {"status": "confirmed"}, format="json"
        )
        self.assertEqual(res.status_code, 404)
