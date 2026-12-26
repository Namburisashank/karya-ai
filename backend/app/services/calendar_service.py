from datetime import datetime
import re

import httpx

from ..core.exceptions import KaryaError
from ..schemas.tool_parameters import (
    CheckCalendarAvailabilityParameters,
    CreateCalendarEventParameters,
)


class CalendarService:

    BASE_URL = "https://www.googleapis.com/calendar/v3"

    @staticmethod
    def _invalid_response():
        return KaryaError(
            "Google Calendar returned an invalid response.",
            "CALENDAR_INVALID_RESPONSE",
            502,
        )

    @staticmethod
    def _parse_datetime(value):
        if not isinstance(value, str):
            raise CalendarService._invalid_response()

        try:
            parsed = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )

            if parsed.utcoffset() is None:
                raise ValueError()

            return parsed

        except ValueError:
            raise CalendarService._invalid_response() from None

    def _post(
        self,
        endpoint,
        access_token,
        payload,
        *,
        side_effect=False,
        params=None,
    ):

        if endpoint not in {
            "/freeBusy",
            "/calendars/primary/events",
        }:
            raise ValueError("Unsupported Calendar endpoint.")

        if (
            not isinstance(access_token, str)
            or not access_token.strip()
            or len(access_token) > 32768
            or "\r" in access_token
            or "\n" in access_token
        ):
            raise KaryaError(
                "Invalid Google credentials.",
                "GOOGLE_INVALID_TOKEN",
                409,
            )

        try:
            with httpx.Client(
                timeout=30.0,
                follow_redirects=False,
                transport=httpx.HTTPTransport(retries=0),
            ) as client:

                response = client.post(
                    self.BASE_URL + endpoint,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    params=params,
                )

                if response.status_code == 401:
                    raise KaryaError(
                        "Reconnect your Google account.",
                        "GOOGLE_RECONNECTION_REQUIRED",
                        409,
                    )

                if response.status_code == 403:
                    raise KaryaError(
                        "Google Calendar permission denied.",
                        "CALENDAR_PERMISSION_DENIED",
                        403,
                    )

                if response.status_code == 409:
                    raise KaryaError(
                        "Calendar event conflict. Verify the calendar.",
                        "CALENDAR_EVENT_CONFLICT",
                        409,
                    )

                if response.status_code == 429:
                    raise KaryaError(
                        "Google Calendar rate limit reached.",
                        "CALENDAR_RATE_LIMIT",
                        429,
                    )

                if response.status_code >= 500:
                    raise KaryaError(
                        "Calendar outcome is unknown. Verify before retrying."
                        if side_effect
                        else "Google Calendar is unavailable.",
                        "CALENDAR_OUTCOME_UNKNOWN"
                        if side_effect
                        else "CALENDAR_UNAVAILABLE",
                        502,
                    )

                response.raise_for_status()

                result = response.json()

                if not isinstance(result, dict):
                    raise self._invalid_response()

                return result

        except KaryaError:
            raise

        except Exception:
            raise KaryaError(
                "Calendar outcome is unknown. Verify before retrying."
                if side_effect
                else "Calendar request failed.",
                "CALENDAR_OUTCOME_UNKNOWN"
                if side_effect
                else "CALENDAR_REQUEST_FAILED",
                502,
            ) from None

    def check_availability(
        self,
        *,
        access_token,
        parameters,
    ):

        parameters = (
            CheckCalendarAvailabilityParameters.model_validate(
                parameters.model_dump(mode="python")
            )
        )

        payload = {
            "timeMin": parameters.start_time.isoformat(),
            "timeMax": parameters.end_time.isoformat(),
            "timeZone": parameters.timezone,
            "items": [{"id": "primary"}],
        }

        result = self._post(
            "/freeBusy",
            access_token,
            payload,
        )

        calendars = result.get("calendars")

        if not isinstance(calendars, dict):
            raise self._invalid_response()

        calendar = calendars.get("primary")

        if (
            not isinstance(calendar, dict)
            or calendar.get("errors")
        ):
            raise KaryaError(
                "Calendar availability could not be verified.",
                "CALENDAR_AVAILABILITY_FAILED",
                502,
            )

        busy = calendar.get("busy")

        if not isinstance(busy, list):
            raise self._invalid_response()

        busy_periods = []

        for period in busy:

            if not isinstance(period, dict):
                raise self._invalid_response()

            start = self._parse_datetime(
                period.get("start")
            )

            end = self._parse_datetime(
                period.get("end")
            )

            if (
                end <= start
                or start < parameters.start_time
                or end > parameters.end_time
            ):
                raise self._invalid_response()

            busy_periods.append({
                "start": start.isoformat(),
                "end": end.isoformat(),
            })

        return {
            "calendar": "primary",
            "available": len(busy_periods) == 0,
            "busy_periods": busy_periods,
            "start_time": parameters.start_time.isoformat(),
            "end_time": parameters.end_time.isoformat(),
            "timezone": parameters.timezone,
        }

    def create_event(
        self,
        *,
        access_token,
        parameters,
        idempotency_key,
    ):

        parameters = (
            CreateCalendarEventParameters.model_validate(
                parameters.model_dump(mode="python")
            )
        )

        if (
            not isinstance(idempotency_key, str)
            or not re.fullmatch(
                r"[a-f0-9]{64}",
                idempotency_key,
            )
        ):
            raise KaryaError(
                "Invalid event execution identifier.",
                "INVALID_IDEMPOTENCY_KEY",
                422,
            )

        event_id = "karta" + idempotency_key

        payload = {
            "id": event_id,
            "summary": parameters.title,
            "start": {
                "dateTime": parameters.start_time.isoformat(),
                "timeZone": parameters.timezone,
            },
            "end": {
                "dateTime": parameters.end_time.isoformat(),
                "timeZone": parameters.timezone,
            },
            "visibility": "private",
        }

        if parameters.description is not None:
            payload["description"] = parameters.description

        if parameters.location is not None:
            payload["location"] = parameters.location

        result = self._post(
            "/calendars/primary/events",
            access_token,
            payload,
            side_effect=True,
            params={"sendUpdates": "none"},
        )

        try:
            if (
                result.get("id") != event_id
                or result.get("status") != "confirmed"
                or result.get("summary") != parameters.title
                or result.get("attendees")
            ):
                raise ValueError()

            start = self._parse_datetime(
                result["start"]["dateTime"]
            )

            end = self._parse_datetime(
                result["end"]["dateTime"]
            )

            if (
                start != parameters.start_time
                or end != parameters.end_time
                or result.get("description", "")
                != (parameters.description or "")
                or result.get("location", "")
                != (parameters.location or "")
            ):
                raise ValueError()

        except Exception:
            raise KaryaError(
                "Calendar event creation could not be verified. "
                "Check Google Calendar before retrying.",
                "CALENDAR_OUTCOME_UNKNOWN",
                502,
            ) from None

        return {
            "event_id": event_id,
            "calendar": "primary",
            "event_status": "confirmed",
            "created": True,
            "title": parameters.title,
            "start_time": start.isoformat(),
            "end_time": end.isoformat(),
            "timezone": parameters.timezone,
            "description": parameters.description,
            "location": parameters.location,
        }


calendar_service = CalendarService()