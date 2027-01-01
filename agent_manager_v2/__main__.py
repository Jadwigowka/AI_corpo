from __future__ import annotations

import argparse
import json
import os
import sys
from getpass import getpass
from pathlib import Path

from .authorization import (
    ActorAuthenticator,
    AuthorizationError,
    AuthorizationPolicy,
    authorize_audited_read,
    load_domain_permission_grants,
)
from .communication import CommunicationError, CommunicationService
from .platform_audit import PlatformAuditor
from .providers import load_env_file
from .registry import RegistryLoader
from .shared_memory_service import SharedMemoryError, SharedMemoryService


def _authenticate_cli_admin(root: Path):
    load_env_file(root)
    domain_secret = os.getenv("DOMAIN_AUTH_SECRET", "")
    if len(domain_secret.encode("utf-8")) < 32:
        raise AuthorizationError("Configure DOMAIN_AUTH_SECRET with at least 32 UTF-8 bytes.")
    actor_id = input("Administrator ID: ").strip()
    organization_id = input("Organization ID: ").strip()
    authenticator = ActorAuthenticator(domain_secret)
    actor = authenticator.authenticate(actor_id, organization_id)
    policy = AuthorizationPolicy(load_domain_permission_grants(root), authenticator)
    return actor, policy


def _agent_organization(row, report):
    hr = report.hr_records.get(row.get("hr_employee_id", ""), {})
    current_org = row.get("current_organization_id", "").strip()
    hr_org = hr.get("_organization_id", "").strip()
    if current_org and hr_org and current_org != hr_org:
        return "CONFLICT"
    return current_org or hr_org or row.get("pending_organization_id", "").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Society Agent Manager v2 — safe foundation")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--audit", action="store_true", help="Read-only audit of registries and personal-memory folders")
    modes.add_argument("--platform-audit", action="store_true", help="Read-only cross-domain AI Society platform audit")
    modes.add_argument("--list", action="store_true", help="List agents from the global Society registry")
    modes.add_argument("--dry-run", action="store_true", help="Show launch eligibility; never calls model APIs")
    modes.add_argument("--usage-report", action="store_true", help="Show local API token/cache/cost telemetry")
    modes.add_argument("--inbox", metavar="AGENT_ID", help="Read an agent's inbox (administrator operation)")
    modes.add_argument("--sent", metavar="AGENT_ID", help="Read an agent's sent messages (administrator operation)")
    modes.add_argument("--threads", metavar="AGENT_ID", help="List an agent's mailbox threads (administrator operation)")
    modes.add_argument("--thread", metavar="THREAD_ID", help="Read one mailbox thread (administrator operation)")
    modes.add_argument("--send", action="store_true", help="Send a message as an agent (administrator operation)")
    modes.add_argument("--gui", action="store_true", help="Open the local administrator communication GUI")
    modes.add_argument("--shared-memory-list", action="store_true", help="List local shared-memory proposals")
    modes.add_argument("--shared-memory-approve", metavar="PROPOSAL_ID", help="Approve and publish one shared-memory proposal")
    modes.add_argument("--shared-memory-reject", metavar="PROPOSAL_ID", help="Reject one shared-memory proposal")
    parser.add_argument("--reason", default="", help="Optional owner review reason")
    parser.add_argument("--from-agent", dest="sender_id")
    parser.add_argument("--mailbox-agent", help="Mailbox agent ID required with --thread")
    parser.add_argument("--to", dest="recipients", action="append", default=[])
    parser.add_argument("--subject", default="")
    parser.add_argument("--body", default="")
    parser.add_argument("--reply-to", default=None, help="Message ID being replied to")
    parser.add_argument("--type", dest="message_type", choices=("DIRECT", "INTERNAL", "OFFICIAL", "PUBLIC", "DEV"), default="DIRECT")
    parser.add_argument("--enable-communication", action="store_true", help="Explicitly enable local messaging for this command")
    args = parser.parse_args()

    root = args.root.resolve()
    if args.shared_memory_list or args.shared_memory_approve or args.shared_memory_reject:
        try:
            actor, policy = _authenticate_cli_admin(root)
            shared_memory = SharedMemoryService(root, policy, actor)
            if args.shared_memory_list:
                print(json.dumps(shared_memory.list_proposals(), ensure_ascii=False, indent=2))
                return 0
            proposal_id = args.shared_memory_approve or args.shared_memory_reject
            decision = "APPROVE" if args.shared_memory_approve else "REJECT"
            secret = getpass("Shared Memory owner secret: ")
            result = shared_memory.review_proposal(
                proposal_id, decision, owner_secret=secret, reason=args.reason,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        except (SharedMemoryError, AuthorizationError, ValueError, OSError) as exc:
            print(f"Shared Memory error: {exc}", file=sys.stderr)
            return 2

    if args.usage_report:
        try:
            actor, policy = _authenticate_cli_admin(root)
            authorize_audited_read(
                root, policy, actor, "usage_report_reader",
                "read_usage_report", "reports/usage",
            )
        except (AuthorizationError, ValueError, OSError) as exc:
            print(f"Usage report access denied: {exc}", file=sys.stderr)
            return 2
        from .usage import UsageTracker
        print(json.dumps(UsageTracker(root).summary(), ensure_ascii=False, indent=2))
        return 0

    if args.audit or args.platform_audit:
        try:
            actor, policy = _authenticate_cli_admin(root)
            role = "domain_report_reader" if args.audit else "platform_audit_reader"
            action = "read_registry_audit" if args.audit else "read_platform_audit"
            resource = "reports/registry_audit" if args.audit else "reports/platform_audit"
            authorize_audited_read(root, policy, actor, role, action, resource)
        except (AuthorizationError, ValueError, OSError) as exc:
            print(f"Report access denied: {exc}", file=sys.stderr)
            return 2
        if args.audit:
            report = RegistryLoader(root).load()
            print(json.dumps(report.summary(), ensure_ascii=False, indent=2))
            return 0 if report.ok else 2
        platform_report = PlatformAuditor(root).run()
        print(json.dumps(platform_report.summary(), ensure_ascii=False, indent=2))
        return 0 if platform_report.ok else 2

    registry_actor = None
    if args.list or args.dry_run:
        try:
            actor, policy = _authenticate_cli_admin(root)
            registry_actor = actor
            authorize_audited_read(
                root, policy, actor, "agent_registry_reader",
                "read_agent_registry_cli", "agent_registry",
            )
        except (AuthorizationError, ValueError, OSError) as exc:
            print(f"Registry access denied: {exc}", file=sys.stderr)
            return 2

    report = RegistryLoader(root).load()
    if not report.ok:
        print("Registry audit failed:", file=sys.stderr)
        for error in report.errors:
            print(f"- {error}", file=sys.stderr)
        return 2

    visible_agents = report.agents
    if registry_actor is not None and registry_actor.organization_id != "GLOBAL":
        visible_agents = [
            row for row in report.agents
            if _agent_organization(row, report) == registry_actor.organization_id
        ]
    if args.list:
        for agent in sorted(visible_agents, key=lambda row: row["agent_id"]):
            print(f'{agent["agent_id"]}\t{agent.get("employment_status", "")}\t{agent.get("current_organization_id", "")}')
        return 0

    if args.dry_run:
        visible_ids = {row["agent_id"] for row in visible_agents}
        eligible_count = sum(1 for agent_id in report.launchable_agents if agent_id in visible_ids)
        print("DRY-RUN: no model API calls, no agent execution, no file writes.")
        print(f"Agents loaded: {len(visible_agents)}")
        print(f"Eligible for runtime: {eligible_count}")
        print("Agent work cycles are independent of world simulation; organization and identity gates still apply.")
        return 0

    service = CommunicationService(root, report.agents, enabled=args.enable_communication)
    try:
        if args.gui:
            if not args.enable_communication:
                raise CommunicationError("GUI requires --enable-communication.")
            from .workspace import launch_agent_manager
            launch_agent_manager(root, report, service)
            return 0
        if args.inbox or args.sent or args.threads or args.thread or args.send:
            if not args.enable_communication:
                raise CommunicationError("Mailbox and send operations require --enable-communication.")
            actor, policy = _authenticate_cli_admin(root)
            service.set_admin_authorization(policy)
            if args.inbox:
                for message in service.admin_inbox(args.inbox, actor):
                    print(json.dumps(message, ensure_ascii=False, indent=2))
                return 0
            if args.sent:
                for message in service.admin_sent(args.sent, actor):
                    print(json.dumps(message, ensure_ascii=False, indent=2))
                return 0
            if args.threads:
                print(json.dumps(
                    service.admin_threads(args.threads, actor),
                    ensure_ascii=False, indent=2,
                ))
                return 0
            if args.thread:
                if not args.mailbox_agent:
                    parser.error("--thread requires --mailbox-agent")
                print(json.dumps(
                    service.admin_thread(args.mailbox_agent, args.thread, actor),
                    ensure_ascii=False, indent=2,
                ))
                return 0
            if not args.sender_id:
                parser.error("--send requires --from-agent")
            message = service.admin_send(
                sender_id=args.sender_id,
                recipient_ids=args.recipients,
                subject=args.subject,
                body=args.body,
                message_type=args.message_type,
                reply_to=args.reply_to,
                actor=actor,
            )
            print(json.dumps(message, ensure_ascii=False, indent=2))
            return 0
    except (CommunicationError, AuthorizationError, ValueError, OSError) as exc:
        print(f"Communication error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
