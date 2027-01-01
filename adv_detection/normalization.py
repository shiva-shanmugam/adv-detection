"""Versioned import suggestions. Every decision uses only one source field."""

import json
import re
from datetime import UTC, datetime

GENERIC = {
    "@timestamp": "EventTime",
    "timestamp": "EventTime",
    "event.action": "Action",
    "event.code": "EventID",
    "event.outcome": "Outcome",
    "source.ip": "SourceIp",
    "destination.ip": "DestinationIp",
    "user.name": "UserName",
    "host.name": "Computer",
    "process.executable": "Image",
    "process.command_line": "CommandLine",
}
ALIASES = {
    "json": GENERIC,
    "jsonl": GENERIC,
    "cloudtrail": {
        "eventTime": "EventTime",
        "eventName": "Action",
        "eventSource": "Provider",
        "sourceIPAddress": "SourceIp",
        "userIdentity.userName": "UserName",
        "userIdentity.arn": "UserArn",
        "awsRegion": "Region",
    },
    "m365": {
        "AuditData.CreationTime": "EventTime",
        "AuditData.Operation": "Action",
        "AuditData.UserId": "UserName",
        "AuditData.ClientIP": "SourceIp",
        "AuditData.ResultStatus": "Outcome",
        "AuditData.Workload": "Provider",
        "AuditData.ObjectId": "ObjectName",
        "Operation": "Action",
        "ClientIP": "SourceIp",
        "UserId": "UserName",
        "ResultStatus": "Outcome",
        "CreationTime": "EventTime",
    },
    "audit": {
        "type": "Action",
        "audit_time": "EventTime",
        "acct": "UserName",
        "addr": "SourceIp",
        "node": "Computer",
        "exe": "Image",
        "res": "Outcome",
    },
    "evtx": {
        "System.Provider.#attributes.Name": "Provider",
        "System.TimeCreated.#attributes.SystemTime": "EventTime",
        "System.EventID": "EventID",
        "System.EventID.#text": "EventID",
        "System.Computer": "Computer",
        "System.Channel": "Channel",
        "EventData.User": "UserName",
        "EventData.IpAddress": "SourceIp",
    },
}


def destination(source, path):
    # Also recognize top-level literal dotted keys in ECS exports.
    lookup = path.replace(r"\.", ".") if source in ("json", "jsonl") else path
    if name := ALIASES[source].get(lookup):
        return name
    if source == "evtx" and path.startswith("EventData."):
        return path.removeprefix("EventData.")
    return path


def utc_time(value, epoch):
    if epoch:
        seconds, _, fraction = value.partition(".")
        stamp = datetime.fromtimestamp(int(seconds), UTC)
    else:
        # Keep all fractional digits, including Windows timestamps with 100 ns precision.
        match = re.fullmatch(
            r"(\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)", value
        )
        if not match:
            return value
        base, fraction, zone = match.groups()
        stamp = datetime.fromisoformat(base + zone).astimezone(UTC)
    suffix = (fraction or "").rstrip("0")
    return stamp.isoformat()[:19] + ("." + suffix if suffix else "") + "Z"


def convert(source, path, literal):
    name = destination(source, path)
    if name not in ("EventTime", "Outcome", "EventID"):
        return literal
    value = json.loads(literal)
    if name == "EventID" and type(value) is int:
        value = str(value)
    elif name == "Outcome" and isinstance(value, str):
        value = {
            "success": "success",
            "succeeded": "success",
            "failure": "failure",
            "failed": "failure",
        }.get(value.lower(), value)
    elif name == "EventTime" and isinstance(value, str):
        try:
            value = utc_time(value, source == "audit" and path == "audit_time")
        except (ValueError, OverflowError, OSError):
            return literal
    return json.dumps(value, ensure_ascii=False)
