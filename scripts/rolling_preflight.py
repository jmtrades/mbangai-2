"""Read Render get_service JSON on stdin. Never deploy, change settings or print credentials."""
import json
import sys


def blockers(service):
    """Minimum topology checks only. A pass cannot certify shared state or live traffic."""
    issues = []
    details = service.get("serviceDetails")
    if not isinstance(details, dict):
        return ["Missing Render service details"]
    if details.get("disk", "unknown") is not None:
        issues.append("Persistent disk attached or disk status unknown")
    replicas = details.get("numInstances")
    if type(replicas) is not int or replicas < 2:
        issues.append("No verified second serving instance")
    if details.get("healthCheckPath") != "/ready":
        issues.append("Traffic is not gated on /ready")
    if (details.get("maintenanceMode") or {}).get("enabled") is not False:
        issues.append("Maintenance mode or unknown traffic status")
    if service.get("autoDeploy") != "no":
        issues.append("Automatic deployment could bypass the release gate")
    return issues


def main():
    try:
        reasons = blockers(json.load(sys.stdin))
    except (ValueError, TypeError, AttributeError):
        reasons = ["Cannot verify Render service metadata"]
    print(json.dumps({"topology": "blocked" if reasons else "eligible_for_rehearsal", "blockers": reasons}))
    return int(bool(reasons))


if __name__ == "__main__":
    sys.exit(main())
