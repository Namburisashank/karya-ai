import unittest
from unittest.mock import patch

from backend.app.core.exceptions import KaryaError
from backend.app.services.calendar_service import CalendarService
from backend.app.schemas.tool_parameters import (
    CheckCalendarAvailabilityParameters,
    CreateCalendarEventParameters,
)


class CalendarServiceTests(unittest.TestCase):

    def setUp(self):
        self.service = CalendarService()
        self.token = "mock-access-token"
        self.key = "a" * 64

        self.start = "2026-12-29T10:00:00+05:30"
        self.end = "2026-12-29T11:00:00+05:30"

        self.availability = CheckCalendarAvailabilityParameters(
            start_time=self.start,
            end_time=self.end,
            timezone="Asia/Kolkata",
        )

        self.event = CreateCalendarEventParameters(
            title="Python Interview Preparation",
            start_time=self.start,
            end_time=self.end,
            timezone="Asia/Kolkata",
            description="Practice Python interview questions.",
            location="Home",
        )

    def check(self):
        return self.service.check_availability(
            access_token=self.token,
            parameters=self.availability,
        )

    def create(self):
        return self.service.create_event(
            access_token=self.token,
            parameters=self.event,
            idempotency_key=self.key,
        )

    def event_response(self):
        return {
            "id": "karta" + self.key,
            "status": "confirmed",
            "summary": self.event.title,
            "description": self.event.description,
            "location": self.event.location,
            "start": {"dateTime": self.start},
            "end": {"dateTime": self.end},
        }

    def test_available_calendar(self):
        with patch.object(
            self.service,
            "_post",
            return_value={
                "calendars": {
                    "primary": {"busy": []}
                }
            },
        ) as mocked:

            result = self.check()

            self.assertTrue(result["available"])
            self.assertEqual(result["busy_periods"], [])

            args = mocked.call_args.args

            self.assertEqual(args[0], "/freeBusy")
            self.assertEqual(
                args[2]["items"],
                [{"id": "primary"}],
            )

    def test_busy_calendar(self):
        with patch.object(
            self.service,
            "_post",
            return_value={
                "calendars": {
                    "primary": {
                        "busy": [{
                            "start": self.start,
                            "end": self.end,
                        }]
                    }
                }
            },
        ):

            result = self.check()

            self.assertFalse(result["available"])
            self.assertEqual(
                len(result["busy_periods"]), 1
            )

    def test_calendar_provider_error(self):
        with patch.object(
            self.service,
            "_post",
            return_value={
                "calendars": {
                    "primary": {
                        "errors": [{"reason": "notFound"}],
                        "busy": [],
                    }
                }
            },
        ):

            with self.assertRaises(KaryaError):
                self.check()

    def test_missing_primary_calendar(self):
        with patch.object(
            self.service,
            "_post",
            return_value={"calendars": {}},
        ):

            with self.assertRaises(KaryaError):
                self.check()

    def test_invalid_busy_period(self):
        with patch.object(
            self.service,
            "_post",
            return_value={
                "calendars": {
                    "primary": {
                        "busy": [{
                            "start": self.end,
                            "end": self.start,
                        }]
                    }
                }
            },
        ):

            with self.assertRaises(KaryaError):
                self.check()

    def test_naive_busy_timestamp_rejected(self):
        with patch.object(
            self.service,
            "_post",
            return_value={
                "calendars": {
                    "primary": {
                        "busy": [{
                            "start": "2026-12-29T10:00:00",
                            "end": self.end,
                        }]
                    }
                }
            },
        ):

            with self.assertRaises(KaryaError):
                self.check()

    def test_create_event_success(self):
        with patch.object(
            self.service,
            "_post",
            return_value=self.event_response(),
        ) as mocked:

            result = self.create()

            self.assertTrue(result["created"])
            self.assertEqual(
                result["event_id"],
                "karta" + self.key,
            )
            self.assertEqual(
                result["event_status"],
                "confirmed",
            )

            args = mocked.call_args.args
            kwargs = mocked.call_args.kwargs

            self.assertEqual(
                args[0],
                "/calendars/primary/events",
            )

            self.assertEqual(
                args[2]["visibility"],
                "private",
            )

            self.assertNotIn("attendees", args[2])

            self.assertTrue(kwargs["side_effect"])

            self.assertEqual(
                kwargs["params"],
                {"sendUpdates": "none"},
            )

    def test_invalid_idempotency_key(self):
        with patch.object(
            self.service,
            "_post",
        ) as mocked:

            with self.assertRaises(KaryaError):
                self.service.create_event(
                    access_token=self.token,
                    parameters=self.event,
                    idempotency_key="invalid",
                )

            mocked.assert_not_called()

    def test_unexpected_event_id(self):
        response = self.event_response()
        response["id"] = "different-event"

        with patch.object(
            self.service,
            "_post",
            return_value=response,
        ):

            with self.assertRaises(KaryaError):
                self.create()

    def test_unexpected_event_title(self):
        response = self.event_response()
        response["summary"] = "Changed title"

        with patch.object(
            self.service,
            "_post",
            return_value=response,
        ):

            with self.assertRaises(KaryaError):
                self.create()

    def test_unexpected_event_time(self):
        response = self.event_response()

        response["start"]["dateTime"] = (
            "2026-12-29T09:00:00+05:30"
        )

        with patch.object(
            self.service,
            "_post",
            return_value=response,
        ):

            with self.assertRaises(KaryaError):
                self.create()

    def test_unexpected_attendees(self):
        response = self.event_response()

        response["attendees"] = [
            {"email": "test@example.invalid"}
        ]

        with patch.object(
            self.service,
            "_post",
            return_value=response,
        ):

            with self.assertRaises(KaryaError):
                self.create()

    def test_unconfirmed_event(self):
        response = self.event_response()
        response["status"] = "cancelled"

        with patch.object(
            self.service,
            "_post",
            return_value=response,
        ):

            with self.assertRaises(KaryaError):
                self.create()

    def test_provider_failure_no_retry(self):
        with patch.object(
            self.service,
            "_post",
            side_effect=KaryaError(
                "Calendar outcome unknown.",
                "CALENDAR_OUTCOME_UNKNOWN",
                502,
            ),
        ) as mocked:

            with self.assertRaises(KaryaError):
                self.create()

            mocked.assert_called_once()


if __name__ == "__main__":
    unittest.main()