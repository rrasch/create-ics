#!/usr/bin/python3

import argparse
import logging
import os
import re
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytz
import tzlocal
from bs4 import BeautifulSoup
from dateutil.parser import parse
from geopy.geocoders import GoogleV3
from icalendar import Calendar, Event

HOME_GYMS = ("Zambetti", "Montag", "Tisch")

logger = logging.getLogger(__name__)


def clean_text(text: str) -> str:
    # Converts \xa0 (and other special Unicode spaces) to standard spaces
    normalized = unicodedata.normalize("NFKC", text)
    # Collapses multiple spaces, tabs, and newlines into a single space
    return " ".join(normalized.split())


def main():
    parser = argparse.ArgumentParser(
        description="Generate calendar file for Riverdale Basketball schedule.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("html_file", help="Input schedule html file")
    parser.add_argument("ics_file", nargs="?", help="Output calendar ics file")
    parser.add_argument(
        "-d", "--debug", action="store_true", help="Enable debugging"
    )
    args = parser.parse_args()

    logging.basicConfig(format="%(levelname)s: %(message)s")
    if args.debug:
        logger.setLevel(logging.DEBUG)

    api_key = os.environ["MAPS_API_KEY"]

    geolocator = GoogleV3(api_key=api_key)

    script_name = Path(__file__).stem

    with open(args.html_file) as f:
        soup = BeautifulSoup(f, "html.parser")

    team_name = soup.find("meta", {"property": "og:site_name"})["content"]
    logger.debug(f"{team_name=}")

    address_lines = (
        soup.find(
            "span",
            class_="site-nav-address--title",
            string="Middle & Upper School",
        )
        .find_next_sibling("p")
        .get_text()
        .split("\n")[1:]
    )
    address = ", ".join([line.strip() for line in address_lines])

    logger.debug(f"{address=}")

    team_address = geolocator.geocode(address).address
    logger.debug(f"{team_address=}")

    schedule_table = soup.find(
        "table", class_=re.compile("athletics-event-table")
    ).tbody

    cal = Calendar()

    # Some properties are required to be compliant
    cal.add("prodid", f"-//{script_name}//{team_name}//EN")
    cal.add("version", "2.0")

    local_timezone = pytz.timezone(tzlocal.get_localzone_name())
    today = datetime.now()
    this_year = today.year
    _next_year = this_year + 1

    for tr in schedule_table.find_all("tr"):
        tds = tr.find_all("td")
        day, date, time, location, game_type, opponent = [
            clean_text(td.get_text().strip()) for td in tds
        ]

        address = None
        map_link = tds[3].find("a")
        if map_link:
            address = parse_qs(urlparse(map_link["href"]).query)["q"][0]

        logger.debug("----------")
        logger.debug(f"{day=}")
        logger.debug(f"{date=}")
        logger.debug(f"{time=}")
        logger.debug(f"{location=}")
        logger.debug(f"{game_type=}")
        logger.debug(f"{opponent=}")
        logger.debug(f"{address=}")

        if not (
            game_type in ["Game", "Scrimmage"] or "game day" in day.lower()
        ):
            continue

        if any(gym in location for gym in HOME_GYMS):
            title = f"{opponent} vs. {team_name}"
            ev_location = team_address
        else:
            title = f"{team_name} vs. {opponent}"
            if address:
                ev_location = geolocator.geocode(address).address
            else:
                ev_location = location

        title += f" Junior Varsity Basketball {game_type.title()}"

        logger.debug(f"{title=}")
        logger.debug(f"{ev_location=}")

        if match := re.search(
            r"^([a-z]+) (\d{1,2})(?:,? (\d{4}))?$", date.lower()
        ):
            logger.debug("matching date: %s", match.groups())
            month = match.group(1).title()
            day = match.group(2).zfill(2)
            year = match.group(3) or this_year
            date_cleaned = f"{month} {day}, {year} {time}"
            logger.debug(f"{date_cleaned=}")
            start_time = parse(date_cleaned)
        else:
            raise ValueError(f"Invalid date: {date}")

        start_time = local_timezone.localize(start_time)
        end_time = start_time + timedelta(hours=1, minutes=30)

        logger.debug("start time: %s", start_time.strftime("%Y-%m-%d %I:%M %p"))
        logger.debug(
            "local start time: %s",
            start_time.astimezone().strftime("%Y-%m-%d %I:%M %p"),
        )
        logger.debug(
            "local end time: %s",
            end_time.astimezone().strftime("%Y-%m-%d %I:%M %p"),
        )

        uid = (
            start_time.strftime("%Y%m%d%I%M%p%Z")
            + "@"
            + team_name.replace(" ", "")
        )

        event = Event()
        event.add("summary", title)
        event.add("description", title)
        event.add("dtstart", start_time)
        event.add("dtend", end_time)
        event.add("location", ev_location)
        event["uid"] = uid
        cal.add_component(event)

    logger.info(f"Calendar has {len(cal.subcomponents)} events.")

    if args.ics_file:
        with open(args.ics_file, "wb") as fh:
            fh.write(cal.to_ical())
    else:
        print(cal.to_ical().decode(), end="")


if __name__ == "__main__":
    main()
