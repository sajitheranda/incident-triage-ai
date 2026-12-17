"""Generate a synthetic IT incident dataset for the incident triage use case.

All names, emails, phone numbers and IDs are FABRICATED. No real or company data is used.

Usage:
    python data/generate_synthetic.py --rows 3000 --out data/generated/incidents.csv
"""
import argparse
import csv
import os
import random

TEAMS = ["NETWORK", "DATABASE", "APPLICATION", "SECURITY", "ACCESS", "INFRASTRUCTURE"]

TEMPLATES = {
    "NETWORK": [
        "VPN connection drops every few minutes for users in {site}",
        "High packet loss between {site} office and the data centre",
        "DNS resolution failing for {service} from the {site} subnet",
        "Wi-Fi access point on floor {floor} not assigning IP addresses",
        "Firewall rule change blocked traffic to {service} on port {port}",
        "Load balancer health checks timing out for {service}",
        "Latency spike on the WAN link to {site}, calls are choppy",
        "Switch port flapping on rack {rack}, intermittent connectivity",
    ],
    "DATABASE": [
        "{db} database CPU at 100 percent, queries timing out",
        "Replication lag on {db} replica is over {num} seconds",
        "Deadlocks reported in {db} during the nightly batch job",
        "Disk almost full on the {db} database server, transaction log growing",
        "Slow query on orders table in {db} after last schema migration",
        "Connection pool exhausted for {db}, too many connections error",
        "Backup job for {db} failed with checksum error",
        "Stored procedure in {db} returning duplicate rows",
    ],
    "APPLICATION": [
        "{service} returns HTTP 500 when submitting the checkout form",
        "Users cannot upload files larger than {num} MB in {service}",
        "Null pointer exception in {service} after release {version}",
        "{service} mobile app crashes on login screen for Android users",
        "Search results in {service} are empty since the last deployment",
        "Memory leak in {service} worker, pods restart every hour",
        "Email notifications from {service} not being sent to customers",
        "Report export in {service} shows wrong totals after version {version}",
    ],
    "SECURITY": [
        "Suspicious login attempts from unknown country on {service} admin portal",
        "Phishing email reported impersonating the finance department",
        "Antivirus detected malware on laptop {asset}",
        "Possible data exfiltration, large outbound transfer from host {asset}",
        "Expired TLS certificate on {service} public website",
        "Unusual privilege escalation alert on server {asset}",
        "Ransomware warning popup on workstation {asset}",
        "Brute force attack detected against SSH on {asset}",
    ],
    "ACCESS": [
        "New joiner cannot log in to {service}, account not provisioned",
        "Password reset link for {service} is not working",
        "User locked out of Active Directory after MFA change",
        "Need read access to the {db} reporting schema for analysis",
        "SSO login loop when opening {service} in the browser",
        "MFA token not received by SMS for {service} login",
        "Leaver account still active in {service}, please disable",
        "Shared mailbox permissions missing for the support team",
    ],
    "INFRASTRUCTURE": [
        "Server {asset} is unreachable after scheduled patching",
        "Kubernetes node {asset} in NotReady state, pods evicted",
        "Disk space critical on file server {asset}",
        "Backup storage array reporting degraded RAID on {asset}",
        "VM {asset} running out of memory, swap usage high",
        "Cloud autoscaling group failing to launch new instances",
        "Power supply failure alarm on rack {rack} in the data centre",
        "Scheduled cron jobs on {asset} did not run overnight",
    ],
}

# Generic sentences that appear for every team: they make the task less trivial.
NOISE = [
    "This is affecting several users.",
    "Started around {time} today.",
    "Please treat as urgent.",
    "No recent changes that we know of.",
    "Customers are complaining.",
    "Workaround is not available.",
    "Issue seen in production only.",
    "Ticket raised on behalf of the service desk.",
]

FIRST = ["Nimal", "Kasun", "Ayesha", "Dilani", "Tharindu", "Sachini", "Ruwan", "Ishara", "Chamara", "Hiruni"]
LAST = ["Perera", "Fernando", "Silva", "Jayasinghe", "Wickramasinghe", "Bandara", "Rathnayake", "Gunawardena"]
SITES = ["Colombo", "Kandy", "Galle", "Jaffna", "Kurunegala", "Negombo"]
SERVICES = ["PayFlow", "OrderHub", "HR Portal", "CRM", "Inventory API", "Customer Portal", "Billing Service"]
DBS = ["PostgreSQL orders", "MySQL billing", "Oracle finance", "MongoDB catalogue", "SQL Server HR"]


def fake_person(rng):
    first, last = rng.choice(FIRST), rng.choice(LAST)
    email = f"{first.lower()}.{last.lower()}{rng.randint(1, 99)}@example-corp.test"
    phone = f"+94 7{rng.randint(0, 8)} {rng.randint(100, 999)} {rng.randint(1000, 9999)}"
    return f"{first} {last}", email, phone


def fill(template, rng):
    return template.format(
        site=rng.choice(SITES),
        service=rng.choice(SERVICES),
        db=rng.choice(DBS),
        floor=rng.randint(1, 12),
        port=rng.choice([22, 80, 443, 1433, 3306, 5432, 8080]),
        rack=f"R{rng.randint(1, 40):02d}",
        num=rng.choice([5, 30, 120, 300, 900]),
        version=f"{rng.randint(1, 5)}.{rng.randint(0, 20)}.{rng.randint(0, 9)}",
        asset=f"{rng.choice(['srv', 'lap', 'vm', 'k8s'])}-{rng.randint(100, 999)}",
        time=f"{rng.randint(0, 23):02d}:{rng.choice(['00', '15', '30', '45'])}",
    )


def make_row(i, rng, label_noise):
    team = rng.choice(TEAMS)
    title = fill(rng.choice(TEMPLATES[team]), rng)
    name, email, phone = fake_person(rng)
    parts = [fill(s, rng) for s in rng.sample(NOISE, k=rng.randint(1, 3))]
    if rng.random() < 0.6:
        parts.append(f"Contact {name} at {email} or {phone}.")
    if rng.random() < 0.2:  # weak cross-team hint, adds realistic ambiguity
        other = rng.choice(TEAMS)
        parts.append("Possibly related: " + fill(rng.choice(TEMPLATES[other]), rng).lower() + ".")
    if rng.random() < label_noise:  # some tickets are mislabelled in real life too
        team = rng.choice(TEAMS)
    return {
        "incident_id": f"INC{100000 + i}",
        "title": title,
        "description": " ".join(parts),
        "reported_by": name,
        "team": team,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--label-noise", type=float, default=0.03)
    parser.add_argument("--out", default="data/generated/incidents.csv")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["incident_id", "title", "description", "reported_by", "team"])
        writer.writeheader()
        for i in range(args.rows):
            writer.writerow(make_row(i, rng, args.label_noise))
    print(f"Wrote {args.rows} synthetic incidents to {args.out}")


if __name__ == "__main__":
    main()
