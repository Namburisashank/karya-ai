import unittest

from backend.app.agent.calendar_guard import (
    guard_calendar_timestamps,
)
from backend.app.schemas.agent import AgentPlanningRequest
from backend.app.schemas.planner import ExecutionPlan


class CalendarGuardTests(unittest.TestCase):

    def setUp(self):

        self.request = AgentPlanningRequest(
            request=(
                "Check availability from "
                "2026-12-29T10:00:00+05:30 to "
                "2026-12-29T11:00:00+05:30 "
                "in Asia/Kolkata. "
                "Only if free, create an event using "
                "exactly the same start time, "
                "end time and timezone."
            )
        )

        self.plan = ExecutionPlan.model_validate({
            "title": "Calendar workflow",
            "intent": "Check availability and create event",
            "language": "en-IN",
            "summary": "Check and conditionally create event.",
            "missing_information": [],
            "actions": [
                {
                    "sequence_number": 1,
                    "action_type": "check_calendar_availability",
                    "title": "Check availability",
                    "description": "Check calendar availability.",
                    "parameters": {
                        "start_time": "2026-12-29T10:00:00+05:30",
                        "end_time": "2026-12-29T11:00:00:00+05:30",
                        "timezone": "Asia/Kolkata",
                    },
                    "depends_on": [],
                },
                {
                    "sequence_number": 2,
                    "action_type": "create_calendar_event",
                    "title": "Create calendar event",
                    "description": "Create event if free.",
                    "parameters": {
                        "title": "Python Interview Preparation",
                        "start_time": "2026-12-29T10:00:00+05:30",
                        "end_time": "2026-10-29T11:00:00+05:00",
                        "timezone": "Asia/Kolkata",
                    },
                    "depends_on": [1],
                },
            ],
        })

    def test_malformed_timestamp_corrected(self):

        result = guard_calendar_timestamps(
            self.plan, self.request
        )

        self.assertEqual(
            result.actions[0].parameters["end_time"],
            "2026-12-29T11:00:00+05:30",
        )

    def test_incorrect_date_and_offset_corrected(self):

        result = guard_calendar_timestamps(
            self.plan, self.request
        )

        self.assertEqual(
            result.actions[1].parameters["end_time"],
            "2026-12-29T11:00:00+05:30",
        )

    def test_dependency_preserved(self):

        result = guard_calendar_timestamps(
            self.plan, self.request
        )

        self.assertEqual(
            result.actions[1].depends_on, [1]
        )

    def test_event_title_preserved(self):

        result = guard_calendar_timestamps(
            self.plan, self.request
        )

        self.assertEqual(
            result.actions[1].parameters["title"],
            "Python Interview Preparation",
        )

    def test_original_plan_not_mutated(self):

        guard_calendar_timestamps(
            self.plan, self.request
        )

        self.assertEqual(
            self.plan.actions[0].parameters["end_time"],
            "2026-12-29T11:00:00:00+05:30",
        )

    def test_natural_language_not_overwritten(self):

        request = AgentPlanningRequest(
            request="Check my calendar tomorrow morning."
        )

        result = guard_calendar_timestamps(
            self.plan, request
        )

        self.assertEqual(result, self.plan)

    def test_invalid_user_range_not_overwritten(self):

        request = AgentPlanningRequest(
            request=self.request.request.replace(
                "2026-12-29T11:00:00+05:30",
                "2026-12-28T11:00:00+05:30",
            )
        )

        result = guard_calendar_timestamps(
            self.plan, request
        )

        self.assertEqual(result, self.plan)

    def test_missing_dependency_not_overwritten(self):

        self.plan.actions[1].depends_on = []

        result = guard_calendar_timestamps(
            self.plan, self.request
        )

        self.assertEqual(result, self.plan)

    def test_multiple_ranges_not_overwritten(self):

        request = AgentPlanningRequest(
            request=self.request.request
            + " Another range from "
            + "2026-12-30T10:00:00+05:30 to "
            + "2026-12-30T11:00:00+05:30 "
            + "in Asia/Kolkata."
        )

        result = guard_calendar_timestamps(
            self.plan, request
        )

        self.assertEqual(result, self.plan)


if __name__ == "__main__":
    unittest.main()
