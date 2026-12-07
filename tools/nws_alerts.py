
"""
nws_alerts.py

Get live weather alerts from the National Weather Service.

The agent can call get_active_alerts(state) to find
current warnings, watches, and advisories.

Examples:
    python tools/nws_alerts.py TX
    python tools/nws_alerts.py CT

This tool does not use our historical DuckDB database.
"""

import argparse
import json
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests


API_URL = "https://api.weather.gov/alerts/active"

# States, DC, and US territories supported by the tool.
VALID_STATES = set("""
AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA
ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK
OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR VI
GU AS MP
""".split())

HEADERS = {
    "User-Agent": "CSE4705-StormIntelligence (student research project)",
    "Accept": "application/geo+json"
}


def get_active_alerts(state):
    """
    Get active NWS alerts for one state.

    Returns a dictionary with:
        status, state, count, alerts, error

    status is:
        ok       - request worked
        error    - request failed
    """

    state = str(state).strip().upper()

    if state not in VALID_STATES:
        return {
            "status": "error",
            "state": state,
            "count": 0,
            "alerts": [],
            "error": "Invalid state code. Use a two-letter US state code."
        }

    alerts = []

    try:
        url = API_URL
        params = {"area": state}

        # Handle additional pages if NWS returns them.
        for page in range(20):

            response = requests.get(
                url,
                headers=HEADERS,
                params=params,
                timeout=20
            )

            response.raise_for_status()
            data = response.json()

            if not isinstance(data.get("features"), list):
                raise ValueError("NWS returned an unexpected response.")

            for feature in data["features"]:

                info = feature.get("properties", {})

                alert = {
                    "id": info.get("id") or feature.get("id"),
                    "event": info.get("event"),
                    "headline": info.get("headline"),
                    "severity": info.get("severity"),
                    "urgency": info.get("urgency"),
                    "certainty": info.get("certainty"),
                    "area": info.get("areaDesc"),
                    "sent": info.get("sent"),
                    "effective": info.get("effective"),
                    "onset": info.get("onset"),
                    "expires": info.get("expires"),
                    "ends": info.get("ends"),
                    "description": info.get("description"),
                    "instruction": info.get("instruction"),
                    "source_url": info.get("id") or feature.get("id")
                }

                alerts.append(alert)

            # The NWS response may provide a next-page URL.
            next_url = data.get("pagination", {}).get("next")

            if not next_url:
                break

            # Only follow pagination links from the official API.
            parsed = urlparse(next_url)

            if (
                parsed.scheme != "https"
                or parsed.hostname != "api.weather.gov"
            ):
                raise ValueError("Unexpected pagination URL.")

            url = next_url
            params = None

        else:
            raise ValueError("Too many alert pages returned.")

        # Avoid duplicate alert IDs.
        unique = {}

        for alert in alerts:
            unique[alert["id"]] = alert

        alerts = list(unique.values())

        # Put the most urgent warnings first.
        priority = {
            "Extreme": 0,
            "Severe": 1,
            "Moderate": 2,
            "Minor": 3,
            "Unknown": 4
        }

        alerts.sort(
            key=lambda a: (
                priority.get(a["severity"], 5),
                a["event"] or ""
            )
        )

        return {
            "status": "ok",
            "state": state,
            "retrieved_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "count": len(alerts),
            "alerts": alerts,
            "error": None
        }

    except requests.RequestException:
        return {
            "status": "error",
            "state": state,
            "count": 0,
            "alerts": [],
            "error": "Could not contact the National Weather Service."
        }

    except (ValueError, KeyError, TypeError):
        return {
            "status": "error",
            "state": state,
            "count": 0,
            "alerts": [],
            "error": "The NWS response could not be processed."
        }


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "state",
        help="Two-letter state code, for example TX or CT"
    )

    args = parser.parse_args()

    result = get_active_alerts(args.state)

    if result["status"] == "error":
        print("Error:", result["error"])
        raise SystemExit(1)

    print(f"\nActive NWS alerts for {result['state']}")
    print("Retrieved:", result["retrieved_at"])
    print("Number of alerts:", result["count"])

    if result["count"] == 0:
        print("No active NWS alerts were returned.")

    else:
        print("\nAlert summary:")

        for alert in result["alerts"]:

            print("\n------------------------------")
            print("Event:", alert["event"])
            print("Severity:", alert["severity"])
            print("Urgency:", alert["urgency"])
            print("Area:", alert["area"])
            print("Expires:", alert["expires"])
            print("Headline:", alert["headline"])
            print("Source:", alert["source_url"])

    # Save full JSON for testing and agent integration.
    # It includes descriptions and safety instructions.
    print("\nFull JSON result:")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
