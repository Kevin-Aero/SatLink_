"""Parse and validate a fixed-width NORAD two-line element set."""

import re
from calendar import isleap
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sgp4.alpha5 import from_alpha5
from sgp4.io import compute_checksum

_CATALOGUE = re.compile(r"(?: *[0-9]+|[A-HJ-NP-Z][0-9]{4})")
# Each pattern encodes the fixed columns after the line number and catalogue ID.
_LINE_1 = re.compile(
    r"[A-Z] [A-Z0-9 ]{8} [0-9]{5}\.[0-9]{8} [ +\-]\.[0-9]{8} "
    r"[ +\-][0-9]{5}[+\-][0-9] [ +\-][0-9]{5}[+\-][0-9] "
    r"[ 0-9] [ 0-9]{3}[0-9]"
)
_ANGLE = r"[ 0-9]{2}[0-9]\.[0-9]{4}"
_LINE_2 = re.compile(
    rf" {_ANGLE} {_ANGLE} [0-9]{{7}} {_ANGLE} {_ANGLE} "
    r"[ 0-9][0-9]\.[0-9]{8}[ 0-9]{4}[0-9]"
)


@dataclass(frozen=True, slots=True)
class TLE:
    """Validated TLE lines and their parsed orbital elements."""

    line1: str
    line2: str
    catalogue_number: int
    epoch_utc: datetime
    inclination_deg: float
    raan_deg: float
    eccentricity: float
    argument_of_perigee_deg: float
    mean_anomaly_deg: float
    mean_motion_rev_per_day: float
    orbital_period_minutes: float
    bstar: float


def _validate_line(line: str, line_number: int, fields: re.Pattern[str]) -> str:
    if not isinstance(line, str):
        raise TypeError(f"TLE line {line_number} must be text.")
    line = line.rstrip("\r\n")
    if len(line) != 69 or not line.isascii() or not line.startswith(f"{line_number} "):
        raise ValueError(
            f"TLE line {line_number} must have 69 ASCII columns with the correct line number."
        )
    if not _CATALOGUE.fullmatch(line[2:7]):
        raise ValueError(f"TLE line {line_number} has an invalid catalogue number.")
    if not fields.fullmatch(line[7:68]):
        raise ValueError(f"TLE line {line_number} has invalid fixed-width fields.")
    if not line[68].isdigit() or int(line[68]) != compute_checksum(line):
        raise ValueError(f"TLE line {line_number} has an invalid checksum.")
    return line


def parse_tle(line1: str, line2: str) -> TLE:
    """Return a validated TLE from two lines, without an optional name line."""
    line1 = _validate_line(line1, 1, _LINE_1)
    line2 = _validate_line(line2, 2, _LINE_2)
    catalogue = from_alpha5(line1[2:7])
    if line1[2:7] != line2[2:7]:
        raise ValueError("TLE catalogue numbers on lines 1 and 2 must match.")
    if catalogue <= 0:
        raise ValueError("TLE catalogue number must be positive.")

    short_year = int(line1[18:20])
    year = short_year + (2000 if short_year < 57 else 1900)
    epoch_day = float(line1[20:32])
    if not 0 <= epoch_day < (367 if isleap(year) else 366):
        raise ValueError(f"TLE epoch day is outside the valid range for {year}.")
    epoch = datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=epoch_day - 1)

    angles = []
    for name, field, maximum in (
        ("Inclination", line2[8:16], 180.0),
        ("RAAN", line2[17:25], 360.0),
        ("Argument of perigee", line2[34:42], 360.0),
        ("Mean anomaly", line2[43:51], 360.0),
    ):
        try:
            angle = float(field)
        except ValueError as error:
            raise ValueError(f"TLE {name} field is malformed.") from error
        if not 0 <= angle <= maximum:
            raise ValueError(f"TLE {name} must be between 0 and {maximum:g} degrees.")
        angles.append(angle)

    inclination, raan, argument_of_perigee, mean_anomaly = angles
    mean_motion = float(line2[52:63])
    if mean_motion <= 0:
        raise ValueError("TLE mean motion must be positive.")
    # The seven unsigned digits encode a fraction strictly below one.
    eccentricity = int(line2[26:33]) / 10_000_000
    mantissa = float(f"{line1[53]}.{line1[54:59]}")
    bstar = mantissa * 10 ** int(line1[59:61])

    return TLE(
        line1=line1,
        line2=line2,
        catalogue_number=catalogue,
        epoch_utc=epoch,
        inclination_deg=inclination,
        raan_deg=raan,
        eccentricity=eccentricity,
        argument_of_perigee_deg=argument_of_perigee,
        mean_anomaly_deg=mean_anomaly,
        mean_motion_rev_per_day=mean_motion,
        orbital_period_minutes=1440 / mean_motion,
        bstar=bstar,
    )
