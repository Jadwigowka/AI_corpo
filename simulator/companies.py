from __future__ import annotations

import uuid
from datetime import date, timedelta
from collections import Counter, defaultdict
from copy import deepcopy
from typing import Any

from .engine import SimulationEngine, SimulationError, parse_datetime
from .store import utc_iso
from .training_catalog import get_training_program, list_training_programs


WORK_ITEM_PRIORITIES = {"LOW", "NORMAL", "HIGH", "URGENT"}


class CompanySimulator:
    """Sandbox-only business operations layered over the deterministic event engine."""

    def __init__(self, engine: SimulationEngine):
        if not engine.sandbox:
            raise SimulationError("Company operations are restricted to the isolated sandbox.")
        self.engine = engine

    def _organization(self, organization_id: str) -> dict[str, Any]:
        entity = self.engine.state["entities"].get(f"org-{organization_id}")
        if entity is None or entity.get("entity_type") != "organization":
            raise SimulationError(f"Unknown organization: {organization_id}")
        return entity

    def _project_work_state(self) -> dict[str, Any]:
        if any(
            event["event_type"] in {
                "company.customer_order_settled",
                "company.intercompany.shipment_delivered",
                "company.transport.intercompany_shipment_arrived",
            }
            and isinstance(event["payload"].get("settlement"), dict)
            for event in self.engine.state["domain_events"]
        ):
            from .economy import EconomySimulator

            EconomySimulator(self.engine)
        state: dict[str, Any] = {
            "projects": {},
            "milestones": {},
            "products": {},
            "customer_orders": {},
            "product_recipes": {},
            "production_orders": {},
            "resources": {},
            "reservations": {},
            "resource_movements": [],
            "work_items": {},
            "employee_skill_profiles": {},
            "employee_trainings": {},
            "position_career_requirements": {},
            "promotion_proposals": {},
            "performance_reviews": {},
            "collaboration_events": {},
            "daily_cycles": [],
        }
        for event in self.engine.state["domain_events"]:
            event_type = event["event_type"]
            payload = event["payload"]
            if event_type == "company.project_created":
                project = deepcopy(payload["project"])
                state["projects"][project["project_id"]] = project
            elif event_type == "company.project_status_changed":
                project = state["projects"].get(payload["project_id"])
                if project is not None:
                    project["status"] = payload["status"]
                    project["updated_at"] = event["occurred_at"]
                    project.setdefault("history", []).append({
                        "status": payload["status"],
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "reason": payload.get("reason", ""),
                    })
            elif event_type == "company.milestone_created":
                milestone = deepcopy(payload["milestone"])
                state["milestones"][milestone["milestone_id"]] = milestone
            elif event_type == "company.milestone_status_changed":
                milestone = state["milestones"].get(payload["milestone_id"])
                if milestone is not None:
                    milestone["status"] = payload["status"]
                    milestone["updated_at"] = event["occurred_at"]
                    milestone.setdefault("history", []).append({
                        "status": payload["status"],
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "reason": payload.get("reason", ""),
                    })
            elif event_type == "company.product_created":
                product = deepcopy(payload["product"])
                product.setdefault("stock_quantity", 0)
                product.setdefault("stock_reserved", 0)
                product.setdefault("reorder_point", None)
                product.setdefault("target_stock", None)
                state["products"][product["product_id"]] = product
            elif event_type == "company.customer_order_created":
                order = deepcopy(payload["order"])
                state["customer_orders"][order["order_id"]] = order
            elif event_type in {"company.intercompany.return_delivered", "company.transport.intercompany_return_arrived"}:
                product = state["products"].get(payload["product_id"])
                if product is not None:
                    product["stock_quantity"] = product.get("stock_quantity", 0) + payload.get("saleable_quantity", payload["quantity"])
                    product["updated_at"] = event["occurred_at"]
            elif event_type == "company.transport.warehouse_transfer_arrived":
                product = state["products"].get(payload["product_id"])
                if product is not None:
                    unavailable = payload.get("damaged_quantity", 0) + payload.get("lost_quantity", 0)
                    product["stock_quantity"] = max(0, product.get("stock_quantity", 0) - unavailable)
                    product["updated_at"] = event["occurred_at"]
            elif event_type in {
                "company.customer_order_accepted",
                "company.customer_order_delivered",
                "company.customer_order_settled",
                "company.intercompany.shipment_delivered",
                "company.transport.intercompany_shipment_arrived",
                "company.customer_order_cancelled",
            }:
                order_id = (
                    payload["settlement"]["order_id"]
                    if event_type == "company.customer_order_settled"
                    else payload["order_id"]
                )
                order = state["customer_orders"].get(order_id)
                if order is not None:
                    product = state["products"].get(order["product_id"])
                    if event_type == "company.customer_order_accepted":
                        order["status"] = "ACCEPTED"
                        order["accepted_at"] = event["occurred_at"]
                        if product is not None:
                            product["stock_reserved"] = product.get("stock_reserved", 0) + order["quantity"]
                    elif event_type in {
                        "company.customer_order_delivered",
                        "company.customer_order_settled",
                        "company.intercompany.shipment_delivered",
                        "company.transport.intercompany_shipment_arrived",
                    }:
                        if event_type in {
                            "company.customer_order_settled",
                            "company.intercompany.shipment_delivered",
                            "company.transport.intercompany_shipment_arrived",
                        } and isinstance(payload.get("settlement"), dict):
                            order["settlement"] = deepcopy(payload["settlement"])
                        if (
                            event_type == "company.transport.intercompany_shipment_arrived"
                            and payload.get("payment_status") == "HELD_FREIGHT_ISSUE"
                        ):
                            order["status"] = "DELIVERED_WITH_ISSUE"
                            order["payment_status"] = "HELD_FREIGHT_ISSUE"
                            order["payment_hold_reason"] = payload.get("payment_hold_reason", "")
                        else:
                            order["status"] = "DELIVERED"
                            if isinstance(payload.get("settlement"), dict):
                                order["payment_status"] = "SETTLED"
                        order["delivered_at"] = event["occurred_at"]
                        if product is not None:
                            product["stock_reserved"] = max(0, product.get("stock_reserved", 0) - order["quantity"])
                            product["stock_quantity"] -= order["quantity"]
                            product["updated_at"] = event["occurred_at"]
                    else:
                        order["status"] = "CANCELLED"
                        order["cancelled_at"] = event["occurred_at"]
                        order["cancel_reason"] = payload.get("reason", "")
                        if product is not None and order.get("accepted_at"):
                            product["stock_reserved"] = max(0, product.get("stock_reserved", 0) - order["quantity"])
                    order["updated_at"] = event["occurred_at"]
                    order.setdefault("history", []).append({
                        "status": order["status"],
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "reason": payload.get("reason", ""),
                    })
            elif event_type == "company.product_recipe_set":
                recipe = deepcopy(payload["recipe"])
                state["product_recipes"][recipe["product_id"]] = recipe
                product = state["products"].get(recipe["product_id"])
                if product is not None:
                    product["recipe_version"] = recipe["version"]
                    product["updated_at"] = event["occurred_at"]
            elif event_type == "company.production_order_created":
                order = deepcopy(payload["order"])
                state["production_orders"][order["production_order_id"]] = order
                for allocation in order["allocations"]:
                    reservation = deepcopy(allocation["reservation"])
                    state["reservations"][reservation["reservation_id"]] = reservation
                    resource = state["resources"].get(reservation["resource_id"])
                    if resource is not None:
                        resource["reserved"] += reservation["remaining"]
                        resource["updated_at"] = event["occurred_at"]
                    state["resource_movements"].append({
                        "movement_id": event["event_id"],
                        "resource_id": reservation["resource_id"],
                        "reservation_id": reservation["reservation_id"],
                        "movement_type": "RESERVED_FOR_PRODUCTION",
                        "quantity": reservation["remaining"],
                        "production_order_id": order["production_order_id"],
                        "at": event["occurred_at"],
                    })
            elif event_type in {"company.production_order_started", "company.production_order_cancelled", "company.production_order_completed"}:
                order = state["production_orders"].get(payload["production_order_id"])
                if order is not None:
                    if event_type == "company.production_order_started":
                        order["status"] = "IN_PROGRESS"
                        order["started_at"] = event["occurred_at"]
                    elif event_type == "company.production_order_cancelled":
                        order["status"] = "CANCELLED"
                        order["cancelled_at"] = event["occurred_at"]
                        order["cancel_reason"] = payload.get("reason", "")
                    else:
                        order["status"] = "COMPLETED"
                        order["completed_at"] = event["occurred_at"]
                        order["result_note"] = payload.get("result_note", "")
                        order["warehouse_id"] = payload.get("warehouse_id")
                        product = state["products"].get(order["product_id"])
                        if product is not None:
                            product["stock_quantity"] = product.get("stock_quantity", 0) + order["quantity"]
                            product["updated_at"] = event["occurred_at"]
                    order["updated_at"] = event["occurred_at"]
                    order.setdefault("history", []).append({
                        "status": order["status"],
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "SYSTEM"),
                    })
                    if event_type != "company.production_order_started":
                        for allocation in order["allocations"]:
                            reservation = state["reservations"].get(allocation["reservation_id"])
                            if reservation is None or reservation["remaining"] <= 0:
                                continue
                            resource = state["resources"].get(reservation["resource_id"])
                            amount = reservation["remaining"]
                            reservation["remaining"] = 0
                            reservation["status"] = (
                                "CONSUMED" if event_type == "company.production_order_completed"
                                else "RELEASED"
                            )
                            reservation["updated_at"] = event["occurred_at"]
                            if resource is not None:
                                resource["reserved"] -= amount
                                if event_type == "company.production_order_completed":
                                    resource["quantity"] -= amount
                                resource["updated_at"] = event["occurred_at"]
                            state["resource_movements"].append({
                                "movement_id": event["event_id"],
                                "resource_id": reservation["resource_id"],
                                "reservation_id": reservation["reservation_id"],
                                "movement_type": (
                                    "CONSUMED_FOR_PRODUCTION"
                                    if event_type == "company.production_order_completed"
                                    else "RELEASED_FROM_PRODUCTION"
                                ),
                                "quantity": amount,
                                "production_order_id": order["production_order_id"],
                                "at": event["occurred_at"],
                            })
            elif event_type == "company.product_status_changed":
                product = state["products"].get(payload["product_id"])
                if product is not None:
                    product["status"] = payload["status"]
                    product["updated_at"] = event["occurred_at"]
                    if payload.get("release_note"):
                        product["release_note"] = payload["release_note"]
                        product["released_at"] = event["occurred_at"]
                    product.setdefault("history", []).append({
                        "status": payload["status"],
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                        "release_note": payload.get("release_note", ""),
                    })
            elif event_type == "company.product_reorder_policy_set":
                product = state["products"].get(payload["product_id"])
                if product is not None:
                    product["reorder_point"] = payload["reorder_point"]
                    product["target_stock"] = payload["target_stock"]
                    product["updated_at"] = event["occurred_at"]
                    product.setdefault("stock_policy_history", []).append({
                        "reorder_point": payload["reorder_point"],
                        "target_stock": payload["target_stock"],
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "OWNER"),
                    })
            elif event_type == "company.resource_created":
                resource = deepcopy(payload["resource"])
                state["resources"][resource["resource_id"]] = resource
            elif event_type == "company.resource_stock_adjusted":
                resource = state["resources"].get(payload["resource_id"])
                if resource is not None:
                    resource["quantity"] += payload["delta"]
                    resource["updated_at"] = event["occurred_at"]
                    state["resource_movements"].append({
                        "movement_id": event["event_id"],
                        "resource_id": payload["resource_id"],
                        "movement_type": "STOCK_ADJUSTMENT",
                        "quantity": payload["delta"],
                        "reason": payload["reason"],
                        "at": event["occurred_at"],
                    })
            elif event_type == "company.resource_reserved":
                reservation = deepcopy(payload["reservation"])
                state["reservations"][reservation["reservation_id"]] = reservation
                resource = state["resources"].get(reservation["resource_id"])
                if resource is not None:
                    resource["reserved"] += reservation["remaining"]
                    resource["updated_at"] = event["occurred_at"]
                state["resource_movements"].append({
                    "movement_id": event["event_id"],
                    "resource_id": reservation["resource_id"],
                    "reservation_id": reservation["reservation_id"],
                    "movement_type": "RESERVED",
                    "quantity": reservation["remaining"],
                    "at": event["occurred_at"],
                })
            elif event_type in {"company.resource_released", "company.resource_consumed"}:
                reservation = state["reservations"].get(payload["reservation_id"])
                if reservation is not None:
                    resource = state["resources"].get(reservation["resource_id"])
                    quantity = payload["quantity"]
                    reservation["remaining"] -= quantity
                    reservation["updated_at"] = event["occurred_at"]
                    if reservation["remaining"] == 0:
                        reservation["status"] = (
                            "CONSUMED" if event_type == "company.resource_consumed" else "RELEASED"
                        )
                    else:
                        reservation["status"] = (
                            "PARTIALLY_CONSUMED" if event_type == "company.resource_consumed"
                            else "PARTIALLY_RELEASED"
                        )
                    if resource is not None:
                        resource["reserved"] -= quantity
                        if event_type == "company.resource_consumed":
                            resource["quantity"] -= quantity
                        resource["updated_at"] = event["occurred_at"]
                    state["resource_movements"].append({
                        "movement_id": event["event_id"],
                        "resource_id": reservation["resource_id"],
                        "reservation_id": payload["reservation_id"],
                        "movement_type": (
                            "CONSUMED" if event_type == "company.resource_consumed" else "RELEASED"
                        ),
                        "quantity": quantity,
                        "reason": payload.get("reason", ""),
                        "at": event["occurred_at"],
                    })
            elif event_type == "company.work_item_created":
                item = deepcopy(payload["work_item"])
                state["work_items"][item["work_item_id"]] = item
            elif event_type == "company.employee_skill_profile_set":
                profile = deepcopy(payload["profile"])
                key = f'{profile["organization_id"]}:{profile["employee_id"]}'
                state["employee_skill_profiles"][key] = profile
            elif event_type == "company.employee_training_created":
                training = deepcopy(payload["training"])
                state["employee_trainings"][training["training_id"]] = training
            elif event_type == "company.employee_training_module_completed":
                training = state["employee_trainings"].get(payload["training_id"])
                if training is not None:
                    training.setdefault("completed_modules", {})[payload["module_id"]] = {
                        "evidence": payload["evidence"],
                        "completed_at": event["occurred_at"],
                        "employee_id": payload["employee_id"],
                    }
                    training["updated_at"] = event["occurred_at"]
            elif event_type in {
                "company.employee_training_started",
                "company.employee_training_submitted",
                "company.employee_training_reviewed",
            }:
                training = state["employee_trainings"].get(payload["training_id"])
                if training is not None:
                    if event_type == "company.employee_training_started":
                        training["status"] = "IN_PROGRESS"
                        training["started_at"] = event["occurred_at"]
                    elif event_type == "company.employee_training_submitted":
                        training["status"] = "SUBMITTED_FOR_REVIEW"
                        training["evidence"] = payload["evidence"]
                        training["submitted_at"] = event["occurred_at"]
                    else:
                        training["status"] = payload["decision"]
                        training["reviewer_id"] = payload["reviewer_id"]
                        training["review_feedback"] = payload.get("feedback", "")
                        if "criterion_results" in payload:
                            training["review_criteria"] = deepcopy(payload["criterion_results"])
                        training["reviewed_at"] = event["occurred_at"]
                        profile = payload.get("skill_profile")
                        if profile is not None:
                            key = f'{profile["organization_id"]}:{profile["employee_id"]}'
                            state["employee_skill_profiles"][key] = deepcopy(profile)
                    training["updated_at"] = event["occurred_at"]
                    training.setdefault("history", []).append({
                        "status": training["status"],
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", payload.get("reviewer_id", "SYSTEM")),
                    })
            elif event_type == "company.position_career_requirements_set":
                policy = deepcopy(payload["policy"])
                state["position_career_requirements"][policy["position_entity_id"]] = policy
            elif event_type == "company.promotion_proposal_created":
                proposal = deepcopy(payload["proposal"])
                state["promotion_proposals"][proposal["proposal_id"]] = proposal
            elif event_type == "company.promotion_proposal_reviewed":
                proposal = state["promotion_proposals"].get(payload["proposal_id"])
                if proposal is not None:
                    proposal["status"] = payload["status"]
                    proposal["reviewer_id"] = payload["reviewer_id"]
                    proposal["review_feedback"] = payload.get("feedback", "")
                    proposal["reviewed_at"] = event["occurred_at"]
                    proposal["updated_at"] = event["occurred_at"]
                    proposal.setdefault("history", []).append({
                        "status": payload["status"],
                        "at": event["occurred_at"],
                        "actor_id": payload["reviewer_id"],
                    })
            elif event_type == "company.employee_performance_review_created":
                review = deepcopy(payload["review"])
                state["performance_reviews"][review["review_id"]] = review
            elif event_type == "company.employee_performance_review_submitted":
                review = state["performance_reviews"].get(payload["review_id"])
                if review is not None:
                    review["status"] = "SUBMITTED_FOR_REVIEW"
                    review["ratings"] = deepcopy(payload["ratings"])
                    review["evidence"] = deepcopy(payload["evidence"])
                    review["overall_score"] = payload["overall_score"]
                    review["evaluator_id"] = payload["evaluator_id"]
                    review["submitted_at"] = event["occurred_at"]
                    review["updated_at"] = event["occurred_at"]
                    review.setdefault("history", []).append({
                        "status": "SUBMITTED_FOR_REVIEW",
                        "at": event["occurred_at"],
                        "actor_id": payload["evaluator_id"],
                    })
            elif event_type == "company.employee_performance_review_finalized":
                review = state["performance_reviews"].get(payload["review_id"])
                if review is not None:
                    review["status"] = payload["decision"]
                    review["reviewer_id"] = payload["reviewer_id"]
                    review["review_feedback"] = payload.get("feedback", "")
                    review["reviewed_at"] = event["occurred_at"]
                    review["updated_at"] = event["occurred_at"]
                    review.setdefault("history", []).append({
                        "status": payload["decision"],
                        "at": event["occurred_at"],
                        "actor_id": payload["reviewer_id"],
                    })
            elif event_type == "company.employee_collaboration_recorded":
                collaboration = deepcopy(payload["collaboration"])
                state["collaboration_events"][collaboration["event_id"]] = collaboration
            elif event_type == "company.work_item_required_skills_set":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["required_skills"] = deepcopy(payload["required_skills"])
                    item["updated_at"] = event["occurred_at"]
            elif event_type == "company.work_item_assigned":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["assignee_id"] = payload["assignee_id"]
                    item["status"] = "ASSIGNED"
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "ASSIGNED",
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "SYSTEM"),
                    })
            elif event_type == "company.work_item_started":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = "IN_PROGRESS"
                    item["started_at"] = event["occurred_at"]
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "IN_PROGRESS",
                        "at": event["occurred_at"],
                        "actor_id": payload["assignee_id"],
                    })
            elif event_type == "company.work_item_submitted":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = "SUBMITTED_FOR_REVIEW"
                    item["result"] = payload["result"]
                    item["submitted_at"] = event["occurred_at"]
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "SUBMITTED_FOR_REVIEW",
                        "at": event["occurred_at"],
                        "actor_id": payload["actor_id"],
                    })
            elif event_type == "company.work_item_reviewed":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = payload["decision"]
                    item["reviewer_id"] = payload["reviewer_id"]
                    item["review_feedback"] = payload.get("feedback", "")
                    item["updated_at"] = event["occurred_at"]
                    if payload["decision"] == "ACCEPTED":
                        item["accepted_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": payload["decision"],
                        "at": event["occurred_at"],
                        "actor_id": payload["reviewer_id"],
                    })
            elif event_type == "company.work_item_failed":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = "FAILED"
                    item["execution_error"] = payload["error"]
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "FAILED",
                        "at": event["occurred_at"],
                        "actor_id": payload["actor_id"],
                    })
            elif event_type == "company.work_item_completed":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = "ACCEPTED"
                    item["result"] = payload["result"]
                    item["accepted_at"] = event["occurred_at"]
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "ACCEPTED",
                        "at": event["occurred_at"],
                        "actor_id": payload["actor_id"],
                    })
            elif event_type == "company.work_item_cancelled":
                item = state["work_items"].get(payload["work_item_id"])
                if item is not None:
                    item["status"] = "CANCELLED"
                    item["cancel_reason"] = payload.get("reason", "")
                    item["updated_at"] = event["occurred_at"]
                    item.setdefault("history", []).append({
                        "status": "CANCELLED",
                        "at": event["occurred_at"],
                        "actor_id": payload.get("actor_id", "SYSTEM"),
                    })
            elif event_type == "company.daily_cycle_recorded":
                state["daily_cycles"].append(deepcopy(payload))
        return state

    PRODUCT_TYPES = {"DIGITAL_PRODUCT", "PHYSICAL_PRODUCT", "SERVICE"}
    PRODUCT_STATUSES = {
        "IDEA", "PLANNING", "DEVELOPMENT", "PROTOTYPE", "AVAILABLE", "RETIRED"
    }
    PRODUCT_TRANSITIONS = {
        "IDEA": {"PLANNING", "RETIRED"},
        "PLANNING": {"DEVELOPMENT", "RETIRED"},
        "DEVELOPMENT": {"PLANNING", "PROTOTYPE", "RETIRED"},
        "PROTOTYPE": {"DEVELOPMENT", "AVAILABLE", "RETIRED"},
        "AVAILABLE": {"RETIRED"},
        "RETIRED": set(),
    }

    def list_products(self, organization_id: str | None = None) -> list[dict[str, Any]]:
        products = self._project_work_state()["products"].values()
        results = []
        for product in products:
            if organization_id and product["organization_id"] != organization_id:
                continue
            results.append(deepcopy(product))
        return sorted(
            results,
            key=lambda product: (
                product["organization_id"],
                product["name"].casefold(),
                product["product_id"],
            ),
        )

    def _get_product(self, product_id: str) -> dict[str, Any]:
        product = self._project_work_state()["products"].get(product_id)
        if product is None:
            raise SimulationError(f"Unknown product: {product_id}")
        return product

    def create_product(
        self,
        organization_id: str,
        name: str,
        product_type: str,
        description: str,
        *,
        project_id: str | None = None,
        created_by: str = "OWNER",
    ) -> dict[str, Any]:
        self._organization(organization_id)
        if not isinstance(name, str) or not 3 <= len(name.strip()) <= 120:
            raise SimulationError("Product or service name must contain 3–120 characters.")
        product_type = str(product_type).upper()
        if product_type not in self.PRODUCT_TYPES:
            raise SimulationError(f"Unsupported product type: {product_type}")
        if not isinstance(description, str) or not 12 <= len(description.strip()) <= 4000:
            raise SimulationError("Product description must contain 12–4000 characters.")
        if project_id:
            project = self._get_project(project_id)
            if project["organization_id"] != organization_id:
                raise SimulationError("Product and project must belong to the same organization.")
            if project["status"] not in {"IDEA", "PLANNING", "ACTIVE"}:
                raise SimulationError("Product can link only to an idea, planning or active project.")
        now = utc_iso(self.engine.simulation_time)
        product_id = f"product-{uuid.uuid4().hex[:16]}"
        product = {
            "product_id": product_id,
            "organization_id": organization_id,
            "name": name.strip(),
            "product_type": product_type,
            "description": description.strip(),
            "project_id": project_id,
            "status": "IDEA",
            "version": "0.1.0",
            "stock_quantity": 0,
            "recipe_version": 0,
            "created_by": created_by,
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "IDEA", "at": now, "actor_id": created_by}],
        }
        self.engine.record_domain_event(
            "company.product_created",
            {"product": product},
        )
        return deepcopy(self._get_product(product_id))

    def change_product_status(
        self,
        product_id: str,
        status: str,
        *,
        actor_id: str = "OWNER",
        release_note: str = "",
    ) -> dict[str, Any]:
        product = self._get_product(product_id)
        target_status = str(status).upper()
        if target_status not in self.PRODUCT_STATUSES:
            raise SimulationError(f"Unsupported product status: {target_status}")
        if target_status not in self.PRODUCT_TRANSITIONS[product["status"]]:
            raise SimulationError(
                f"Invalid product status transition: {product['status']} -> {target_status}."
            )
        if target_status == "AVAILABLE":
            if not isinstance(release_note, str) or not 12 <= len(release_note.strip()) <= 2000:
                raise SimulationError("A release note of 12–2000 characters is required.")
            project_id = product.get("project_id")
            if project_id:
                project = self._get_project(project_id)
                if project["status"] != "COMPLETED":
                    raise SimulationError("A linked project must be completed before product release.")
        self.engine.record_domain_event(
            "company.product_status_changed",
            {
                "product_id": product_id,
                "status": target_status,
                "actor_id": actor_id,
                "release_note": release_note.strip() if target_status == "AVAILABLE" else "",
            },
        )
        return deepcopy(self._get_product(product_id))

    def set_product_reorder_policy(
        self,
        product_id: str,
        reorder_point: int,
        target_stock: int,
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        product = self._get_product(product_id)
        if product["product_type"] != "PHYSICAL_PRODUCT":
            raise SimulationError("Finished-stock planning is limited to physical products.")
        if product["status"] not in {"PROTOTYPE", "AVAILABLE"}:
            raise SimulationError("A product must be in PROTOTYPE or AVAILABLE status to set a stock policy.")
        if type(reorder_point) is not int or reorder_point < 0:
            raise SimulationError("Reorder point must be a non-negative integer.")
        if type(target_stock) is not int or target_stock <= reorder_point:
            raise SimulationError("Target stock must be an integer greater than the reorder point.")
        self.engine.record_domain_event("company.product_reorder_policy_set", {
            "product_id": product_id,
            "reorder_point": reorder_point,
            "target_stock": target_stock,
            "actor_id": actor_id,
        })
        return deepcopy(self._get_product(product_id))

    def production_recommendations(
        self, organization_id: str | None = None,
    ) -> list[dict[str, Any]]:
        state = self._project_work_state()
        results = []
        for product in state["products"].values():
            if organization_id and product["organization_id"] != organization_id:
                continue
            reorder_point = product.get("reorder_point")
            target_stock = product.get("target_stock")
            if reorder_point is None or target_stock is None:
                continue

            active_production = sum(
                order["quantity"] for order in state["production_orders"].values()
                if order["product_id"] == product["product_id"]
                and order["status"] in {"RESERVED", "IN_PROGRESS"}
            )
            on_hand = product.get("stock_quantity", 0)
            reserved = product.get("stock_reserved", 0)
            available_stock = max(0, on_hand - reserved)
            projected_stock = available_stock + active_production
            recommended_quantity = max(0, target_stock - projected_stock)

            recipe = state["product_recipes"].get(product["product_id"])
            material_requirements = []
            max_producible: int | None = None
            if recipe:
                for component in recipe["components"]:
                    resource = state["resources"].get(component["resource_id"])
                    if resource is None:
                        max_producible = 0
                        material_requirements.append({
                            "resource_id": component["resource_id"],
                            "resource_name": component["resource_name"],
                            "unit": component["unit"],
                            "quantity_per_unit": component["quantity_per_unit"],
                            "available_quantity": 0,
                            "required_quantity": component["quantity_per_unit"] * recommended_quantity,
                            "shortage_quantity": component["quantity_per_unit"] * recommended_quantity,
                        })
                        continue
                    available = max(0, resource["quantity"] - resource["reserved"])
                    per_unit = component["quantity_per_unit"]
                    possible = available // per_unit
                    max_producible = possible if max_producible is None else min(max_producible, possible)
                    required = per_unit * recommended_quantity
                    material_requirements.append({
                        "resource_id": resource["resource_id"],
                        "resource_name": resource["name"],
                        "unit": resource["unit"],
                        "quantity_per_unit": per_unit,
                        "available_quantity": available,
                        "required_quantity": required,
                        "shortage_quantity": max(0, required - available),
                    })
            else:
                max_producible = 0

            if recommended_quantity <= 0:
                status = "STOCK_SUFFICIENT"
            elif product["status"] not in {"PROTOTYPE", "AVAILABLE"}:
                status = "PRODUCT_NOT_PRODUCIBLE"
            elif not recipe:
                status = "NO_RECIPE"
            elif max_producible == 0:
                status = "MATERIAL_SHORTAGE"
            elif max_producible < recommended_quantity:
                status = "PARTIAL_MATERIALS"
            else:
                status = "READY"

            actionable_quantity = (
                min(recommended_quantity, max_producible or 0)
                if status in {"PARTIAL_MATERIALS", "READY"} else 0
            )
            results.append({
                "product_id": product["product_id"],
                "organization_id": product["organization_id"],
                "product_name": product["name"],
                "product_status": product["status"],
                "reorder_point": reorder_point,
                "target_stock": target_stock,
                "stock_quantity": on_hand,
                "stock_reserved": reserved,
                "available_stock": available_stock,
                "active_production_quantity": active_production,
                "projected_stock": projected_stock,
                "recommended_quantity": recommended_quantity,
                "max_producible_quantity": max_producible or 0,
                "actionable_quantity": actionable_quantity,
                "status": status,
                "material_requirements": material_requirements,
            })
        return sorted(
            results,
            key=lambda item: (
                item["organization_id"],
                item["status"] == "STOCK_SUFFICIENT",
                item["product_name"].casefold(),
                item["product_id"],
            ),
        )

    def create_recommended_production_order(
        self, product_id: str, *, created_by: str = "OWNER",
    ) -> dict[str, Any]:
        recommendations = {
            item["product_id"]: item
            for item in self.production_recommendations()
        }
        recommendation = recommendations.get(product_id)
        if recommendation is None:
            raise SimulationError("No finished-stock policy exists for this product.")
        quantity = recommendation["actionable_quantity"]
        if quantity <= 0:
            raise SimulationError(
                f"Production is not currently actionable: {recommendation['status']}."
            )
        return self.create_production_order(
            product_id,
            quantity,
            created_by=created_by,
            reason=(
                f"Replenishment recommendation: target {recommendation['target_stock']}, "
                f"projected stock {recommendation['projected_stock']}."
            ),
        )

    PRODUCTION_ORDER_STATUSES = {"RESERVED", "IN_PROGRESS", "COMPLETED", "CANCELLED"}

    def get_product_recipe(self, product_id: str) -> dict[str, Any] | None:
        self._get_product(product_id)
        recipe = self._project_work_state()["product_recipes"].get(product_id)
        return deepcopy(recipe) if recipe is not None else None

    def set_product_recipe(
        self,
        product_id: str,
        components: list[dict[str, Any]],
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        product = self._get_product(product_id)
        if product["product_type"] != "PHYSICAL_PRODUCT":
            raise SimulationError("Production recipes are currently limited to physical products.")
        if not isinstance(components, list) or not 1 <= len(components) <= 50:
            raise SimulationError("A production recipe must contain 1–50 components.")
        normalized = []
        seen_resources: set[str] = set()
        for component in components:
            if not isinstance(component, dict):
                raise SimulationError("Each recipe component must be an object.")
            resource_id = component.get("resource_id")
            quantity = component.get("quantity_per_unit")
            if not isinstance(resource_id, str) or not resource_id.strip():
                raise SimulationError("Each recipe component requires a resource_id.")
            if type(quantity) is not int or quantity <= 0:
                raise SimulationError("Recipe quantity_per_unit must be a positive integer.")
            if resource_id in seen_resources:
                raise SimulationError(f"Duplicate resource in recipe: {resource_id}")
            seen_resources.add(resource_id)
            resource = self._get_resource(resource_id)
            if resource["organization_id"] != product["organization_id"]:
                raise SimulationError("Product and recipe resources must belong to the same organization.")
            normalized.append({
                "resource_id": resource_id,
                "resource_name": resource["name"],
                "unit": resource["unit"],
                "quantity_per_unit": quantity,
            })

        active_orders = [
            order for order in self._project_work_state()["production_orders"].values()
            if order["product_id"] == product_id
            and order["status"] in {"RESERVED", "IN_PROGRESS"}
        ]
        if active_orders:
            raise SimulationError("Cannot change a recipe while production orders are active.")
        existing = self.get_product_recipe(product_id)
        version = int(existing["version"]) + 1 if existing else 1
        recipe = {
            "product_id": product_id,
            "organization_id": product["organization_id"],
            "version": version,
            "components": normalized,
            "updated_at": utc_iso(self.engine.simulation_time),
            "updated_by": actor_id,
        }
        self.engine.record_domain_event("company.product_recipe_set", {"recipe": recipe})
        return deepcopy(self.get_product_recipe(product_id))

    def list_production_orders(
        self,
        organization_id: str | None = None,
        product_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        orders = self._project_work_state()["production_orders"].values()
        results = []
        for order in orders:
            if organization_id and order["organization_id"] != organization_id:
                continue
            if product_id and order["product_id"] != product_id:
                continue
            if status and order["status"] != status:
                continue
            results.append(deepcopy(order))
        return sorted(
            results,
            key=lambda order: (order["created_at"], order["production_order_id"]),
        )

    def _get_production_order(self, production_order_id: str) -> dict[str, Any]:
        order = self._project_work_state()["production_orders"].get(production_order_id)
        if order is None:
            raise SimulationError(f"Unknown production order: {production_order_id}")
        return order

    def create_production_order(
        self,
        product_id: str,
        quantity: int,
        *,
        project_id: str | None = None,
        created_by: str = "OWNER",
        reason: str = "",
    ) -> dict[str, Any]:
        product = self._get_product(product_id)
        if product["product_type"] != "PHYSICAL_PRODUCT":
            raise SimulationError("Production orders are currently limited to physical products.")
        if product["status"] not in {"PROTOTYPE", "AVAILABLE"}:
            raise SimulationError("A product must be in PROTOTYPE or AVAILABLE status before production.")
        if type(quantity) is not int or quantity <= 0:
            raise SimulationError("Production quantity must be a positive integer.")
        if project_id:
            project = self._get_project(project_id)
            if project["organization_id"] != product["organization_id"]:
                raise SimulationError("Production project and product must belong to the same organization.")
            if project["status"] != "ACTIVE":
                raise SimulationError("Production can be linked only to an ACTIVE project.")
        recipe = self.get_product_recipe(product_id)
        if recipe is None:
            raise SimulationError("A product recipe must be configured before production.")

        allocations = []
        for component in recipe["components"]:
            resource = self._get_resource(component["resource_id"])
            required = component["quantity_per_unit"] * quantity
            if resource["available"] < required:
                raise SimulationError(
                    f"Insufficient {resource['name']}: {resource['available']} {resource['unit']} available, "
                    f"{required} required."
                )
            reservation_id = f"reservation-{uuid.uuid4().hex[:16]}"
            allocations.append({
                "resource_id": resource["resource_id"],
                "resource_name": resource["name"],
                "unit": resource["unit"],
                "quantity": required,
                "reservation_id": reservation_id,
                "reservation": {
                    "reservation_id": reservation_id,
                    "organization_id": product["organization_id"],
                    "resource_id": resource["resource_id"],
                    "project_id": project_id,
                    "production_order_id": None,
                    "quantity": required,
                    "remaining": required,
                    "status": "RESERVED",
                    "reason": f"Production of {product['name']}: {reason}".strip(),
                    "created_by": created_by,
                    "created_at": utc_iso(self.engine.simulation_time),
                    "updated_at": utc_iso(self.engine.simulation_time),
                },
            })

        production_order_id = f"production-{uuid.uuid4().hex[:16]}"
        for allocation in allocations:
            allocation["reservation"]["production_order_id"] = production_order_id
        now = utc_iso(self.engine.simulation_time)
        order = {
            "production_order_id": production_order_id,
            "organization_id": product["organization_id"],
            "product_id": product_id,
            "product_name": product["name"],
            "quantity": quantity,
            "status": "RESERVED",
            "recipe_version": recipe["version"],
            "project_id": project_id,
            "allocations": allocations,
            "reason": reason.strip(),
            "created_by": created_by,
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "RESERVED", "at": now, "actor_id": created_by}],
        }
        self.engine.record_domain_event(
            "company.production_order_created",
            {"order": order},
        )
        return deepcopy(self._get_production_order(production_order_id))

    def start_production_order(
        self,
        production_order_id: str,
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        order = self._get_production_order(production_order_id)
        if order["status"] != "RESERVED":
            raise SimulationError("Only a RESERVED production order can be started.")
        if order.get("project_id"):
            project = self._get_project(order["project_id"])
            if project["status"] != "ACTIVE":
                raise SimulationError("The linked project must remain ACTIVE during production.")
        for allocation in order["allocations"]:
            reservation = self._get_reservation(allocation["reservation_id"])
            if reservation["remaining"] != allocation["quantity"]:
                raise SimulationError("Production reservation is no longer intact.")
        self.engine.record_domain_event(
            "company.production_order_started",
            {"production_order_id": production_order_id, "actor_id": actor_id},
        )
        return deepcopy(self._get_production_order(production_order_id))

    def complete_production_order(
        self,
        production_order_id: str,
        *,
        actor_id: str = "OWNER",
        result_note: str = "",
        warehouse_id: str | None = None,
    ) -> dict[str, Any]:
        order = self._get_production_order(production_order_id)
        if order["status"] != "IN_PROGRESS":
            raise SimulationError("Only an IN_PROGRESS production order can be completed.")
        product = self._get_product(order["product_id"])
        if product["status"] not in {"PROTOTYPE", "AVAILABLE"}:
            raise SimulationError("Product is no longer in a production-enabled status.")
        for allocation in order["allocations"]:
            reservation = self._get_reservation(allocation["reservation_id"])
            resource = self._get_resource(allocation["resource_id"])
            if reservation["remaining"] != allocation["quantity"]:
                raise SimulationError("Production reservation is no longer intact.")
            if resource["reserved"] < allocation["quantity"] or resource["quantity"] < allocation["quantity"]:
                raise SimulationError("Reserved production resources are no longer available.")

        from .logistics import LogisticsSimulator

        logistics = LogisticsSimulator(self.engine)
        warehouse_state = logistics._state()
        warehouses = [
            warehouse for warehouse in warehouse_state["warehouses"].values()
            if warehouse["organization_id"] == order["organization_id"]
            and warehouse["status"] == "ACTIVE"
        ]
        destination_warehouse_id = None
        if warehouses:
            destination_warehouse_id = warehouse_id or warehouses[0]["warehouse_id"]
            destination = logistics._warehouse(destination_warehouse_id)
            if destination["organization_id"] != order["organization_id"]:
                raise SimulationError("Production output must be received by a warehouse of the product organization.")
            capacity = destination.get("capacity_units")
            if capacity is not None:
                occupancy = logistics._warehouse_occupancy(logistics._state(), destination_warehouse_id)
                if occupancy + order["quantity"] > capacity:
                    raise SimulationError("Production output would exceed warehouse capacity.")
        elif warehouse_id is not None:
            raise SimulationError("Cannot select a warehouse because the organization has no active warehouses.")

        self.engine.record_domain_event(
            "company.production_order_completed",
            {
                "production_order_id": production_order_id,
                "product_id": order["product_id"],
                "quantity": order["quantity"],
                "warehouse_id": destination_warehouse_id,
                "actor_id": actor_id,
                "result_note": result_note.strip(),
            },
        )
        return deepcopy(self._get_production_order(production_order_id))

    def cancel_production_order(
        self,
        production_order_id: str,
        reason: str,
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        order = self._get_production_order(production_order_id)
        if order["status"] not in {"RESERVED", "IN_PROGRESS"}:
            raise SimulationError("Only reserved or in-progress production can be cancelled.")
        if not isinstance(reason, str) or not 4 <= len(reason.strip()) <= 1000:
            raise SimulationError("Production cancellation requires a 4–1000 character reason.")
        self.engine.record_domain_event(
            "company.production_order_cancelled",
            {
                "production_order_id": production_order_id,
                "actor_id": actor_id,
                "reason": reason.strip(),
            },
        )
        return deepcopy(self._get_production_order(production_order_id))

    RESOURCE_CATEGORIES = {
        "HARDWARE", "SOFTWARE_LICENSE", "MATERIAL", "FACILITY", "OTHER"
    }

    def list_resources(self, organization_id: str | None = None) -> list[dict[str, Any]]:
        resources = self._project_work_state()["resources"].values()
        results = []
        for resource in resources:
            if organization_id and resource["organization_id"] != organization_id:
                continue
            item = deepcopy(resource)
            item["available"] = item["quantity"] - item["reserved"]
            item["below_reorder_level"] = item["available"] <= item["reorder_level"]
            results.append(item)
        return sorted(
            results,
            key=lambda resource: (
                resource["organization_id"],
                resource["category"],
                resource["name"].casefold(),
                resource["resource_id"],
            ),
        )

    def create_resource(
        self,
        organization_id: str,
        name: str,
        category: str,
        unit: str,
        *,
        quantity: int = 0,
        reorder_level: int = 0,
        description: str = "",
        created_by: str = "OWNER",
    ) -> dict[str, Any]:
        self._organization(organization_id)
        if not isinstance(name, str) or not 2 <= len(name.strip()) <= 120:
            raise SimulationError("Resource name must contain 2–120 characters.")
        category = str(category).upper()
        if category not in self.RESOURCE_CATEGORIES:
            raise SimulationError(f"Unsupported resource category: {category}")
        if not isinstance(unit, str) or not 1 <= len(unit.strip()) <= 24:
            raise SimulationError("Resource unit must contain 1–24 characters.")
        if type(quantity) is not int or quantity < 0:
            raise SimulationError("Resource quantity must be a non-negative integer.")
        if type(reorder_level) is not int or reorder_level < 0:
            raise SimulationError("Resource reorder level must be a non-negative integer.")
        if not isinstance(description, str) or len(description) > 2000:
            raise SimulationError("Resource description cannot exceed 2000 characters.")
        now = utc_iso(self.engine.simulation_time)
        resource_id = f"resource-{uuid.uuid4().hex[:16]}"
        resource = {
            "resource_id": resource_id,
            "organization_id": organization_id,
            "name": name.strip(),
            "category": category,
            "unit": unit.strip(),
            "quantity": quantity,
            "reserved": 0,
            "reorder_level": reorder_level,
            "description": description.strip(),
            "created_by": created_by,
            "created_at": now,
            "updated_at": now,
        }
        self.engine.record_domain_event(
            "company.resource_created",
            {"resource": resource},
        )
        return next(
            item for item in self.list_resources(organization_id)
            if item["resource_id"] == resource_id
        )

    def _get_resource(self, resource_id: str) -> dict[str, Any]:
        resource = self._project_work_state()["resources"].get(resource_id)
        if resource is None:
            raise SimulationError(f"Unknown resource: {resource_id}")
        item = deepcopy(resource)
        item["available"] = item["quantity"] - item["reserved"]
        return item

    def adjust_resource_stock(
        self,
        resource_id: str,
        delta: int,
        reason: str,
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        resource = self._get_resource(resource_id)
        if type(delta) is not int or delta == 0:
            raise SimulationError("Stock adjustment must be a non-zero integer.")
        if not isinstance(reason, str) or not 4 <= len(reason.strip()) <= 1000:
            raise SimulationError("Stock adjustment requires a 4–1000 character reason.")
        if resource["quantity"] + delta < resource["reserved"]:
            raise SimulationError("Stock cannot be reduced below the quantity already reserved.")
        self.engine.record_domain_event(
            "company.resource_stock_adjusted",
            {
                "resource_id": resource_id,
                "delta": delta,
                "reason": reason.strip(),
                "actor_id": actor_id,
            },
        )
        return self._get_resource(resource_id)

    def list_reservations(
        self,
        organization_id: str | None = None,
        project_id: str | None = None,
        active_only: bool = True,
    ) -> list[dict[str, Any]]:
        reservations = self._project_work_state()["reservations"].values()
        results = []
        for reservation in reservations:
            if organization_id and reservation["organization_id"] != organization_id:
                continue
            if project_id and reservation.get("project_id") != project_id:
                continue
            if active_only and reservation["remaining"] <= 0:
                continue
            results.append(deepcopy(reservation))
        return sorted(
            results,
            key=lambda reservation: (
                reservation["created_at"],
                reservation["reservation_id"],
            ),
        )

    def reserve_resource(
        self,
        resource_id: str,
        quantity: int,
        *,
        project_id: str | None = None,
        created_by: str = "OWNER",
        reason: str = "",
    ) -> dict[str, Any]:
        resource = self._get_resource(resource_id)
        if type(quantity) is not int or quantity <= 0:
            raise SimulationError("Reservation quantity must be a positive integer.")
        if quantity > resource["available"]:
            raise SimulationError(
                f"Insufficient available resource quantity: {resource['available']} {resource['unit']}."
            )
        if project_id:
            project = self._get_project(project_id)
            if project["organization_id"] != resource["organization_id"]:
                raise SimulationError("Resource and project must belong to the same organization.")
            if project["status"] not in {"PLANNING", "ACTIVE"}:
                raise SimulationError("Resources can be reserved only for planning or active projects.")
        now = utc_iso(self.engine.simulation_time)
        reservation_id = f"reservation-{uuid.uuid4().hex[:16]}"
        reservation = {
            "reservation_id": reservation_id,
            "organization_id": resource["organization_id"],
            "resource_id": resource_id,
            "project_id": project_id,
            "quantity": quantity,
            "remaining": quantity,
            "status": "RESERVED",
            "reason": reason.strip(),
            "created_by": created_by,
            "created_at": now,
            "updated_at": now,
        }
        self.engine.record_domain_event(
            "company.resource_reserved",
            {"reservation": reservation},
        )
        return deepcopy(self._project_work_state()["reservations"][reservation_id])

    def _get_reservation(self, reservation_id: str) -> dict[str, Any]:
        reservation = self._project_work_state()["reservations"].get(reservation_id)
        if reservation is None:
            raise SimulationError(f"Unknown reservation: {reservation_id}")
        return reservation

    def release_resource_reservation(
        self,
        reservation_id: str,
        quantity: int | None = None,
        reason: str = "Reservation released.",
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        reservation = self._get_reservation(reservation_id)
        if reservation["remaining"] <= 0:
            raise SimulationError("This reservation has no remaining quantity.")
        amount = reservation["remaining"] if quantity is None else quantity
        if type(amount) is not int or amount <= 0 or amount > reservation["remaining"]:
            raise SimulationError("Release quantity must be positive and no greater than the remaining reservation.")
        if not isinstance(reason, str) or len(reason.strip()) > 1000:
            raise SimulationError("Invalid reservation release reason.")
        self.engine.record_domain_event(
            "company.resource_released",
            {
                "reservation_id": reservation_id,
                "quantity": amount,
                "reason": reason.strip(),
                "actor_id": actor_id,
            },
        )
        return deepcopy(self._get_reservation(reservation_id))

    def consume_resource_reservation(
        self,
        reservation_id: str,
        quantity: int | None = None,
        *,
        actor_id: str = "SYSTEM",
        reason: str = "",
    ) -> dict[str, Any]:
        reservation = self._get_reservation(reservation_id)
        if reservation["remaining"] <= 0:
            raise SimulationError("This reservation has no remaining quantity.")
        amount = reservation["remaining"] if quantity is None else quantity
        if type(amount) is not int or amount <= 0 or amount > reservation["remaining"]:
            raise SimulationError("Consumption quantity must be positive and no greater than the remaining reservation.")
        self.engine.record_domain_event(
            "company.resource_consumed",
            {
                "reservation_id": reservation_id,
                "quantity": amount,
                "reason": reason.strip(),
                "actor_id": actor_id,
            },
        )
        return deepcopy(self._get_reservation(reservation_id))

    PROJECT_STATUSES = {
        "IDEA", "PLANNING", "ACTIVE", "BLOCKED", "PAUSED", "COMPLETED", "ABANDONED"
    }
    PROJECT_TRANSITIONS = {
        "IDEA": {"PLANNING", "ABANDONED"},
        "PLANNING": {"ACTIVE", "PAUSED", "ABANDONED"},
        "ACTIVE": {"BLOCKED", "PAUSED", "COMPLETED"},
        "BLOCKED": {"ACTIVE", "PAUSED", "ABANDONED"},
        "PAUSED": {"PLANNING", "ACTIVE", "ABANDONED"},
        "COMPLETED": set(),
        "ABANDONED": set(),
    }
    MILESTONE_STATUSES = {"OPEN", "IN_PROGRESS", "BLOCKED", "COMPLETED", "CANCELLED"}
    MILESTONE_TRANSITIONS = {
        "OPEN": {"IN_PROGRESS", "BLOCKED", "CANCELLED"},
        "IN_PROGRESS": {"BLOCKED", "COMPLETED", "CANCELLED"},
        "BLOCKED": {"IN_PROGRESS", "CANCELLED"},
        "COMPLETED": set(),
        "CANCELLED": set(),
    }

    def list_projects(self, organization_id: str | None = None) -> list[dict[str, Any]]:
        projects = self._project_work_state()["projects"].values()
        results = []
        for project in projects:
            if organization_id and project["organization_id"] != organization_id:
                continue
            results.append(deepcopy(project))
        return sorted(
            results,
            key=lambda project: (project["created_at"], project["project_id"]),
        )

    def _get_project(self, project_id: str) -> dict[str, Any]:
        project = self._project_work_state()["projects"].get(project_id)
        if project is None:
            raise SimulationError(f"Unknown project: {project_id}")
        return project

    def create_project(
        self,
        organization_id: str,
        title: str,
        description: str,
        *,
        owner_id: str = "OWNER",
        target_at: str | None = None,
    ) -> dict[str, Any]:
        self._organization(organization_id)
        if not isinstance(title, str) or not 4 <= len(title.strip()) <= 120:
            raise SimulationError("Project title must contain 4–120 characters.")
        if not isinstance(description, str) or not 12 <= len(description.strip()) <= 4000:
            raise SimulationError("Project description must contain 12–4000 characters.")
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise SimulationError("Project owner ID is required.")
        target = None
        if target_at is not None:
            target_datetime = parse_datetime(target_at)
            if target_datetime < self.engine.simulation_time:
                raise SimulationError("Project target date cannot be in the past.")
            target = utc_iso(target_datetime)
        now = utc_iso(self.engine.simulation_time)
        project_id = f"project-{uuid.uuid4().hex[:16]}"
        project = {
            "project_id": project_id,
            "organization_id": organization_id,
            "title": title.strip(),
            "description": description.strip(),
            "owner_id": owner_id.strip(),
            "status": "IDEA",
            "target_at": target,
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "IDEA", "at": now, "actor_id": owner_id.strip()}],
        }
        self.engine.record_domain_event("company.project_created", {"project": project})
        return deepcopy(self._get_project(project_id))

    def change_project_status(
        self,
        project_id: str,
        status: str,
        *,
        actor_id: str = "OWNER",
        reason: str = "",
    ) -> dict[str, Any]:
        project = self._get_project(project_id)
        target_status = str(status).upper()
        if target_status not in self.PROJECT_STATUSES:
            raise SimulationError(f"Unsupported project status: {target_status}")
        if target_status not in self.PROJECT_TRANSITIONS[project["status"]]:
            raise SimulationError(
                f"Invalid project status transition: {project['status']} -> {target_status}."
            )
        if target_status == "COMPLETED":
            milestones = [
                milestone for milestone in self._project_work_state()["milestones"].values()
                if milestone["project_id"] == project_id
            ]
            incomplete = [
                milestone["milestone_id"] for milestone in milestones
                if milestone["status"] not in {"COMPLETED", "CANCELLED"}
            ]
            if incomplete:
                raise SimulationError(
                    "Project cannot be completed while milestones remain open: "
                    + ", ".join(incomplete)
                )
        self.engine.record_domain_event(
            "company.project_status_changed",
            {
                "project_id": project_id,
                "status": target_status,
                "actor_id": actor_id,
                "reason": reason.strip(),
            },
        )
        return deepcopy(self._get_project(project_id))

    def create_milestone(
        self,
        project_id: str,
        title: str,
        description: str,
        *,
        due_at: str | None = None,
        created_by: str = "OWNER",
    ) -> dict[str, Any]:
        project = self._get_project(project_id)
        if project["status"] not in {"PLANNING", "ACTIVE"}:
            raise SimulationError("Milestones can be added only to planning or active projects.")
        if not isinstance(title, str) or not 3 <= len(title.strip()) <= 120:
            raise SimulationError("Milestone title must contain 3–120 characters.")
        if not isinstance(description, str) or not 8 <= len(description.strip()) <= 2000:
            raise SimulationError("Milestone description must contain 8–2000 characters.")
        target = None
        if due_at is not None:
            due_datetime = parse_datetime(due_at)
            if due_datetime < self.engine.simulation_time:
                raise SimulationError("Milestone due date cannot be in the past.")
            target = utc_iso(due_datetime)
        now = utc_iso(self.engine.simulation_time)
        milestone_id = f"milestone-{uuid.uuid4().hex[:16]}"
        milestone = {
            "milestone_id": milestone_id,
            "project_id": project_id,
            "organization_id": project["organization_id"],
            "title": title.strip(),
            "description": description.strip(),
            "status": "OPEN",
            "due_at": target,
            "created_at": now,
            "updated_at": now,
            "created_by": created_by,
            "history": [{"status": "OPEN", "at": now, "actor_id": created_by}],
        }
        self.engine.record_domain_event(
            "company.milestone_created",
            {"milestone": milestone},
        )
        return deepcopy(self._project_work_state()["milestones"][milestone_id])

    def list_milestones(self, project_id: str) -> list[dict[str, Any]]:
        self._get_project(project_id)
        milestones = self._project_work_state()["milestones"].values()
        results = [
            deepcopy(milestone)
            for milestone in milestones
            if milestone["project_id"] == project_id
        ]
        return sorted(
            results,
            key=lambda milestone: (
                milestone.get("due_at") or "9999",
                milestone["created_at"],
                milestone["milestone_id"],
            ),
        )

    def change_milestone_status(
        self,
        milestone_id: str,
        status: str,
        *,
        actor_id: str = "OWNER",
        reason: str = "",
    ) -> dict[str, Any]:
        milestone = self._project_work_state()["milestones"].get(milestone_id)
        if milestone is None:
            raise SimulationError(f"Unknown milestone: {milestone_id}")
        target_status = str(status).upper()
        if target_status not in self.MILESTONE_STATUSES:
            raise SimulationError(f"Unsupported milestone status: {target_status}")
        if target_status not in self.MILESTONE_TRANSITIONS[milestone["status"]]:
            raise SimulationError(
                f"Invalid milestone status transition: {milestone['status']} -> {target_status}."
            )
        self.engine.record_domain_event(
            "company.milestone_status_changed",
            {
                "milestone_id": milestone_id,
                "status": target_status,
                "actor_id": actor_id,
                "reason": reason.strip(),
            },
        )
        return deepcopy(self._project_work_state()["milestones"][milestone_id])

    @staticmethod
    def _normalize_skill_key(name: str) -> str:
        return " ".join(name.casefold().split())

    @classmethod
    def _normalize_skill_requirements(
        cls, requirements: list[dict[str, Any]] | None,
    ) -> list[dict[str, Any]]:
        if requirements is None:
            return []
        if not isinstance(requirements, list) or len(requirements) > 30:
            raise SimulationError("A task may require up to 30 skills.")
        normalized = []
        seen: set[str] = set()
        for requirement in requirements:
            if not isinstance(requirement, dict):
                raise SimulationError("Each required skill must be an object.")
            name = requirement.get("name")
            level = requirement.get("min_level")
            if not isinstance(name, str) or not 2 <= len(name.strip()) <= 80:
                raise SimulationError("Skill names must contain 2–80 characters.")
            key = cls._normalize_skill_key(name.strip())
            if key in seen:
                raise SimulationError(f"Duplicate required skill: {name.strip()}")
            seen.add(key)
            if type(level) is not int or not 1 <= level <= 5:
                raise SimulationError("Required skill minimum level must be an integer from 1 to 5.")
            normalized.append({"name": name.strip(), "key": key, "min_level": level})
        return normalized

    def set_employee_skill_profile(
        self,
        organization_id: str,
        employee_id: str,
        skills: list[dict[str, Any]],
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        self._organization(organization_id)
        employment = self.engine.state["entities"].get(
            f"employment-{organization_id}-{employee_id}"
        )
        if employment is None or employment.get("entity_type") != "employment":
            raise SimulationError(f"Unknown employee: {employee_id} in {organization_id}.")
        if employment["attributes"].get("employment_status") != "active_working_assignment":
            raise SimulationError("Skill profiles can be updated only for active employees.")
        person = self.engine.state["entities"].get(f"agent-{employee_id}")
        if person is None or person.get("entity_type") != "person":
            raise SimulationError("A Society person record is required for a skill profile.")
        if not isinstance(skills, list) or len(skills) > 50:
            raise SimulationError("An employee skill profile may contain up to 50 skills.")
        normalized = []
        seen: set[str] = set()
        for skill in skills:
            if not isinstance(skill, dict):
                raise SimulationError("Each employee skill must be an object.")
            name = skill.get("name")
            level = skill.get("level")
            verified = skill.get("verified", False)
            evidence = skill.get("evidence", "")
            if not isinstance(name, str) or not 2 <= len(name.strip()) <= 80:
                raise SimulationError("Skill names must contain 2–80 characters.")
            key = self._normalize_skill_key(name.strip())
            if key in seen:
                raise SimulationError(f"Duplicate employee skill: {name.strip()}")
            seen.add(key)
            if type(level) is not int or not 1 <= level <= 5:
                raise SimulationError("Employee skill level must be an integer from 1 to 5.")
            if type(verified) is not bool:
                raise SimulationError("Skill verification flag must be boolean.")
            if not isinstance(evidence, str) or len(evidence.strip()) > 1000:
                raise SimulationError("Skill evidence must be text of at most 1000 characters.")
            if verified and len(evidence.strip()) < 8:
                raise SimulationError("Verified skills require an evidence note of at least 8 characters.")
            normalized.append({
                "name": name.strip(),
                "key": key,
                "level": level,
                "verified": verified,
                "evidence": evidence.strip(),
            })
        now = utc_iso(self.engine.simulation_time)
        profile = {
            "organization_id": organization_id,
            "employee_id": employee_id,
            "skills": normalized,
            "updated_at": now,
            "updated_by": actor_id,
        }
        self.engine.record_domain_event(
            "company.employee_skill_profile_set", {"profile": profile},
        )
        return deepcopy(self._project_work_state()["employee_skill_profiles"][
            f"{organization_id}:{employee_id}"
        ])

    def get_employee_skill_profile(
        self, organization_id: str, employee_id: str,
    ) -> dict[str, Any] | None:
        profile = self._project_work_state()["employee_skill_profiles"].get(
            f"{organization_id}:{employee_id}"
        )
        return deepcopy(profile) if profile is not None else None

    def list_employee_skill_profiles(
        self, organization_id: str | None = None,
    ) -> list[dict[str, Any]]:
        profiles = self._project_work_state()["employee_skill_profiles"].values()
        results = [
            deepcopy(profile) for profile in profiles
            if organization_id is None or profile["organization_id"] == organization_id
        ]
        return sorted(
            results, key=lambda profile: (profile["organization_id"], profile["employee_id"]),
        )

    def _position_entity_and_organization(
        self, position_entity_id: str,
    ) -> tuple[dict[str, Any], str]:
        entities = self.engine.state["entities"]
        entity = entities.get(position_entity_id)
        if entity is None:
            matches = [
                candidate for candidate in entities.values()
                if candidate.get("entity_type") == "position"
                and candidate.get("attributes", {}).get("position_id") == position_entity_id
            ]
            if len(matches) > 1:
                raise SimulationError(
                    f"Position ID {position_entity_id} is ambiguous; use its full sandbox entity ID."
                )
            entity = matches[0] if matches else None
        if entity is None or entity.get("entity_type") != "position":
            raise SimulationError(f"Unknown position: {position_entity_id}")

        organization_id = None
        for organization in entities.values():
            if organization.get("entity_type") != "organization":
                continue
            candidate_id = organization.get("attributes", {}).get("organization_id")
            if candidate_id and entity["entity_id"].startswith(f"position-{candidate_id}-"):
                organization_id = candidate_id
                break
        if organization_id is None:
            raise SimulationError("The position is not linked to a registered organization.")
        return entity, organization_id

    @classmethod
    def _normalize_career_requirements(
        cls, requirements: dict[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(requirements, dict):
            raise SimulationError("Career requirements must be a JSON object.")

        min_tenure = requirements.get("min_tenure_days", 0)
        min_accepted = requirements.get("min_accepted_tasks", 0)
        max_failed = requirements.get("max_failed_attempts")
        if type(min_tenure) is not int or not 0 <= min_tenure <= 36500:
            raise SimulationError("min_tenure_days must be an integer from 0 to 36500.")
        if type(min_accepted) is not int or not 0 <= min_accepted <= 100000:
            raise SimulationError("min_accepted_tasks must be an integer from 0 to 100000.")
        if max_failed is not None and (
            type(max_failed) is not int or not 0 <= max_failed <= 100000
        ):
            raise SimulationError("max_failed_attempts must be null or an integer from 0 to 100000.")

        required_skills = cls._normalize_skill_requirements(
            requirements.get("required_skills", []),
        )
        normalized_departments = []
        normalized_roles = []
        for field, destination in (
            ("eligible_source_departments", normalized_departments),
            ("eligible_source_roles", normalized_roles),
        ):
            values = requirements.get(field, [])
            if not isinstance(values, list) or len(values) > 30:
                raise SimulationError(f"{field} must be a list of at most 30 values.")
            seen: set[str] = set()
            for value in values:
                if not isinstance(value, str) or not 2 <= len(value.strip()) <= 80:
                    raise SimulationError(f"Each {field} entry must contain 2–80 characters.")
                key = " ".join(value.casefold().split())
                if key in seen:
                    raise SimulationError(f"Duplicate value in {field}: {value.strip()}")
                seen.add(key)
                destination.append(value.strip())

        return {
            "min_tenure_days": min_tenure,
            "min_accepted_tasks": min_accepted,
            "max_failed_attempts": max_failed,
            "required_skills": required_skills,
            "eligible_source_departments": normalized_departments,
            "eligible_source_roles": normalized_roles,
        }

    def list_promotion_positions(
        self,
        organization_id: str | None = None,
        *,
        vacant_only: bool = True,
    ) -> list[dict[str, Any]]:
        policies = self._project_work_state()["position_career_requirements"]
        positions = []
        for entity in self.engine.state["entities"].values():
            if entity.get("entity_type") != "position":
                continue
            try:
                position, org_id = self._position_entity_and_organization(entity["entity_id"])
            except SimulationError:
                continue
            if organization_id is not None and org_id != organization_id:
                continue
            attrs = position.get("attributes", {})
            occupancy = str(attrs.get("occupancy_status") or position.get("status", "")).strip()
            is_vacant = occupancy.casefold() == "vacant"
            if vacant_only and not is_vacant:
                continue
            policy = policies.get(position["entity_id"])
            positions.append({
                "position_entity_id": position["entity_id"],
                "position_id": attrs.get("position_id", position["entity_id"]),
                "organization_id": org_id,
                "department": attrs.get("department", ""),
                "role": attrs.get("role", ""),
                "quantity": attrs.get("quantity", "1"),
                "occupancy_status": occupancy,
                "is_vacant": is_vacant,
                "career_policy_configured": policy is not None,
                "career_policy": deepcopy(policy) if policy is not None else None,
            })
        return sorted(
            positions,
            key=lambda item: (
                item["organization_id"], item["department"], item["role"],
                item["position_id"],
            ),
        )

    def set_position_career_requirements(
        self,
        position_entity_id: str,
        requirements: dict[str, Any],
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        position, organization_id = self._position_entity_and_organization(position_entity_id)
        attrs = position.get("attributes", {})
        if str(attrs.get("occupancy_status") or position.get("status", "")).casefold() != "vacant":
            raise SimulationError("Career requirements can be configured only for a vacant position.")
        if not isinstance(actor_id, str) or not actor_id.strip():
            raise SimulationError("actor_id must be a non-empty actor ID.")
        normalized = self._normalize_career_requirements(requirements)
        now = utc_iso(self.engine.simulation_time)
        policy = {
            "position_entity_id": position["entity_id"],
            "position_id": attrs.get("position_id", position["entity_id"]),
            "organization_id": organization_id,
            "target_role": attrs.get("role", ""),
            "target_department": attrs.get("department", ""),
            **normalized,
            "updated_at": now,
            "updated_by": actor_id.strip(),
        }
        self.engine.record_domain_event(
            "company.position_career_requirements_set", {"policy": policy},
        )
        return deepcopy(self._project_work_state()["position_career_requirements"][
            position["entity_id"]
        ])

    def get_position_career_requirements(
        self, position_entity_id: str,
    ) -> dict[str, Any] | None:
        position, _ = self._position_entity_and_organization(position_entity_id)
        policy = self._project_work_state()["position_career_requirements"].get(
            position["entity_id"],
        )
        return deepcopy(policy) if policy is not None else None

    def list_position_career_requirements(
        self, organization_id: str | None = None,
    ) -> list[dict[str, Any]]:
        policies = self._project_work_state()["position_career_requirements"].values()
        results = [
            deepcopy(policy) for policy in policies
            if organization_id is None or policy["organization_id"] == organization_id
        ]
        return sorted(
            results, key=lambda policy: (
                policy["organization_id"], policy["target_department"],
                policy["target_role"], policy["position_entity_id"],
            ),
        )

    def recommend_promotions(
        self,
        position_entity_id: str | None = None,
        organization_id: str | None = None,
    ) -> list[dict[str, Any]]:
        state = self._project_work_state()
        policies = state["position_career_requirements"]
        work_items = list(state["work_items"].values())
        positions = self.list_promotion_positions(organization_id, vacant_only=True)
        if position_entity_id is not None:
            position, position_org = self._position_entity_and_organization(position_entity_id)
            if organization_id is not None and organization_id != position_org:
                raise SimulationError("The selected position belongs to another organization.")
            positions = [
                row for row in positions
                if row["position_entity_id"] == position["entity_id"]
            ]
        recommendations = []
        for target in positions:
            policy = policies.get(target["position_entity_id"])
            if policy is None:
                continue
            current_position_role = target["role"]
            current_position_department = target["department"]
            if (
                policy["target_role"] != current_position_role
                or policy["target_department"] != current_position_department
            ):
                continue
            allowed_departments = {
                value.casefold() for value in policy["eligible_source_departments"]
            }
            allowed_roles = {
                value.casefold() for value in policy["eligible_source_roles"]
            }
            required_skills = policy["required_skills"]
            for employment in self.engine.state["entities"].values():
                if employment.get("entity_type") != "employment":
                    continue
                attrs = employment.get("attributes", {})
                employee_id = attrs.get("employee_id")
                if not employee_id or not employment["entity_id"].startswith(
                    f'employment-{target["organization_id"]}-'
                ):
                    continue
                if attrs.get("employment_status") != "active_working_assignment":
                    continue
                person = self.engine.state["entities"].get(f"agent-{employee_id}")
                if person is None or person.get("entity_type") != "person":
                    continue

                current_department = str(attrs.get("department") or "Unassigned")
                current_role = str(attrs.get("role") or "Unassigned")
                employee_items = [
                    item for item in work_items
                    if item["organization_id"] == target["organization_id"]
                    and item.get("assignee_id") == employee_id
                ]
                accepted_tasks = sum(item["status"] == "ACCEPTED" for item in employee_items)
                failed_attempts = sum(
                    1 for item in work_items
                    if item["organization_id"] == target["organization_id"]
                    for entry in item.get("history", [])
                    if entry.get("status") == "FAILED"
                    and entry.get("actor_id") == employee_id
                )
                start_date_value = str(attrs.get("start_date") or "").strip()
                tenure_days = None
                if start_date_value:
                    try:
                        start_date = date.fromisoformat(start_date_value[:10])
                        tenure_days = (self.engine.simulation_time.date() - start_date).days
                    except ValueError:
                        tenure_days = None
                tenure_ok = (
                    policy["min_tenure_days"] == 0
                    or (tenure_days is not None and tenure_days >= policy["min_tenure_days"])
                )
                accepted_ok = accepted_tasks >= policy["min_accepted_tasks"]
                failed_ok = (
                    policy["max_failed_attempts"] is None
                    or failed_attempts <= policy["max_failed_attempts"]
                )
                department_ok = (
                    not allowed_departments or current_department.casefold() in allowed_departments
                )
                role_ok = not allowed_roles or current_role.casefold() in allowed_roles

                profile = state["employee_skill_profiles"].get(
                    f'{target["organization_id"]}:{employee_id}', {},
                )
                profile_skills = {
                    skill["key"]: skill for skill in profile.get("skills", [])
                }
                matched_skills = []
                missing_skills = []
                unverified_skills = []
                insufficient_skills = []
                for required in required_skills:
                    skill = profile_skills.get(required["key"])
                    if skill is None:
                        missing_skills.append(required["name"])
                    elif not skill["verified"]:
                        unverified_skills.append(required["name"])
                    elif skill["level"] < required["min_level"]:
                        insufficient_skills.append({
                            "name": required["name"],
                            "required_level": required["min_level"],
                            "employee_level": skill["level"],
                        })
                    else:
                        matched_skills.append(required["name"])
                skill_coverage = (
                    len(matched_skills) / len(required_skills) if required_skills else 1.0
                )
                skills_ok = len(matched_skills) == len(required_skills)

                reasons = []
                if not tenure_ok:
                    reasons.append(
                        "brak wymaganego stażu"
                        if tenure_days is None
                        else f"staż {tenure_days}/{policy['min_tenure_days']} dni"
                    )
                if not accepted_ok:
                    reasons.append(
                        f"zaakceptowane zadania {accepted_tasks}/{policy['min_accepted_tasks']}"
                    )
                if not failed_ok:
                    reasons.append(
                        f"błędy {failed_attempts}/{policy['max_failed_attempts']} (limit)"
                    )
                if not department_ok:
                    reasons.append("niedozwolony dział źródłowy")
                if not role_ok:
                    reasons.append("niedozwolona rola źródłowa")
                if missing_skills:
                    reasons.append("brak kompetencji: " + ", ".join(missing_skills))
                if unverified_skills:
                    reasons.append("niezweryfikowane kompetencje: " + ", ".join(unverified_skills))
                if insufficient_skills:
                    reasons.append("za niski poziom: " + ", ".join(
                        f'{entry["name"]} ({entry["employee_level"]}/{entry["required_level"]})'
                        for entry in insufficient_skills
                    ))
                eligible = (
                    tenure_ok and accepted_ok and failed_ok and department_ok
                    and role_ok and skills_ok
                )
                recommendations.append({
                    **target,
                    "target_role": target["role"],
                    "target_department": target["department"],
                    "employee_id": employee_id,
                    "display_name": (
                        person.get("attributes", {}).get("display_name")
                        or person.get("attributes", {}).get("name")
                        or employee_id
                    ),
                    "current_role": current_role,
                    "current_department": current_department,
                    "runtime_status": person.get("attributes", {}).get("runtime_status", "not_verified"),
                    "tenure_days": tenure_days,
                    "accepted_tasks": accepted_tasks,
                    "failed_attempts": failed_attempts,
                    "matched_skill_count": len(matched_skills),
                    "required_skill_count": len(required_skills),
                    "skill_coverage": round(skill_coverage, 3),
                    "matched_skills": matched_skills,
                    "missing_skills": missing_skills,
                    "unverified_skills": unverified_skills,
                    "insufficient_skills": insufficient_skills,
                    "tenure_ok": tenure_ok,
                    "accepted_tasks_ok": accepted_ok,
                    "failed_attempts_ok": failed_ok,
                    "source_department_ok": department_ok,
                    "source_role_ok": role_ok,
                    "skills_ok": skills_ok,
                    "eligible": eligible,
                    "reasons": reasons,
                })
        return sorted(
            recommendations,
            key=lambda row: (
                not row["eligible"],
                -row["skill_coverage"],
                -row["accepted_tasks"],
                row["failed_attempts"],
                -(row["tenure_days"] if row["tenure_days"] is not None else -1),
                row["current_department"].casefold() != row["target_department"].casefold(),
                row["position_entity_id"],
                row["employee_id"],
            ),
        )

    def list_promotion_proposals(
        self,
        organization_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        proposals = self._project_work_state()["promotion_proposals"].values()
        results = [
            deepcopy(proposal) for proposal in proposals
            if (organization_id is None or proposal["organization_id"] == organization_id)
            and (status is None or proposal["status"] == status.upper())
        ]
        return sorted(
            results, key=lambda proposal: (proposal["created_at"], proposal["proposal_id"]),
        )

    def create_promotion_proposal(
        self,
        position_entity_id: str,
        employee_id: str,
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        position, organization_id = self._position_entity_and_organization(position_entity_id)
        if not isinstance(actor_id, str) or not actor_id.strip():
            raise SimulationError("actor_id must be a non-empty actor ID.")
        active_proposals = [
            proposal for proposal in self.list_promotion_proposals(organization_id)
            if proposal["position_entity_id"] == position["entity_id"]
            and proposal["status"] in {"PROPOSED", "APPROVED_FOR_HR_REVIEW"}
        ]
        if active_proposals:
            raise SimulationError("This position already has an active promotion proposal.")
        recommendation = next((
            row for row in self.recommend_promotions(position["entity_id"])
            if row["employee_id"] == employee_id
        ), None)
        if recommendation is None:
            raise SimulationError("The employee is not an eligible candidate for this position.")
        if not recommendation["eligible"]:
            raise SimulationError(
                "The employee does not meet the career requirements: "
                + "; ".join(recommendation["reasons"])
            )

        now = utc_iso(self.engine.simulation_time)
        proposal_id = f"promotion-{uuid.uuid4().hex[:16]}"
        proposal = {
            "proposal_id": proposal_id,
            "organization_id": organization_id,
            "position_entity_id": position["entity_id"],
            "position_id": position.get("attributes", {}).get("position_id", position["entity_id"]),
            "employee_id": employee_id,
            "display_name": recommendation["display_name"],
            "source_role": recommendation["current_role"],
            "source_department": recommendation["current_department"],
            "target_role": recommendation["target_role"],
            "target_department": recommendation["target_department"],
            "eligibility_snapshot": {
                "tenure_days": recommendation["tenure_days"],
                "accepted_tasks": recommendation["accepted_tasks"],
                "failed_attempts": recommendation["failed_attempts"],
                "matched_skills": deepcopy(recommendation["matched_skills"]),
                "required_skill_count": recommendation["required_skill_count"],
            },
            "status": "PROPOSED",
            "created_by": actor_id.strip(),
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "PROPOSED", "at": now, "actor_id": actor_id.strip()}],
        }
        self.engine.record_domain_event(
            "company.promotion_proposal_created", {"proposal": proposal},
        )
        return deepcopy(self._project_work_state()["promotion_proposals"][proposal_id])

    def review_promotion_proposal(
        self,
        proposal_id: str,
        decision: str,
        *,
        reviewer_id: str = "OWNER",
        feedback: str = "",
    ) -> dict[str, Any]:
        proposal = self._project_work_state()["promotion_proposals"].get(proposal_id)
        if proposal is None:
            raise SimulationError(f"Unknown promotion proposal: {proposal_id}")
        if proposal["status"] != "PROPOSED":
            raise SimulationError("Only pending promotion proposals can be reviewed.")
        decision = str(decision).upper()
        if decision not in {"APPROVED", "REJECTED"}:
            raise SimulationError("Promotion decision must be APPROVED or REJECTED.")
        if not isinstance(reviewer_id, str) or not reviewer_id.strip():
            raise SimulationError("A reviewer ID is required.")
        if reviewer_id.strip() == proposal["employee_id"]:
            raise SimulationError("An employee cannot approve their own promotion proposal.")
        if reviewer_id.strip() != "OWNER":
            raise SimulationError("Only OWNER may approve or reject a promotion proposal.")
        if not isinstance(feedback, str) or len(feedback.strip()) > 1000:
            raise SimulationError("Promotion review feedback must be text of at most 1000 characters.")

        status = "REJECTED"
        if decision == "APPROVED":
            active_other = [
                item for item in self.list_promotion_proposals(proposal["organization_id"])
                if item["proposal_id"] != proposal_id
                and item["position_entity_id"] == proposal["position_entity_id"]
                and item["status"] == "APPROVED_FOR_HR_REVIEW"
            ]
            if active_other:
                raise SimulationError("Another promotion proposal for this position was already approved.")
            current = next((
                row for row in self.recommend_promotions(proposal["position_entity_id"])
                if row["employee_id"] == proposal["employee_id"]
            ), None)
            if current is None or not current["eligible"]:
                reasons = "; ".join(current["reasons"]) if current else "position is no longer available"
                raise SimulationError(
                    "Promotion candidate no longer meets the career requirements: " + reasons
                )
            status = "APPROVED_FOR_HR_REVIEW"

        self.engine.record_domain_event(
            "company.promotion_proposal_reviewed",
            {
                "proposal_id": proposal_id,
                "status": status,
                "reviewer_id": reviewer_id.strip(),
                "feedback": feedback.strip(),
            },
        )
        return deepcopy(self._project_work_state()["promotion_proposals"][proposal_id])

    def _get_employee_training(self, training_id: str) -> dict[str, Any]:
        training = self._project_work_state()["employee_trainings"].get(training_id)
        if training is None:
            raise SimulationError(f"Unknown employee training: {training_id}")
        return training

    def _validate_training_employee(self, organization_id: str, employee_id: str) -> None:
        self._organization(organization_id)
        employment = self.engine.state["entities"].get(
            f"employment-{organization_id}-{employee_id}"
        )
        if employment is None or employment.get("entity_type") != "employment":
            raise SimulationError(f"Unknown employee: {employee_id} in {organization_id}.")
        if employment["attributes"].get("employment_status") != "active_working_assignment":
            raise SimulationError("Training is available only for active employees.")
        person = self.engine.state["entities"].get(f"agent-{employee_id}")
        if person is None or person.get("entity_type") != "person":
            raise SimulationError("A Society person record is required for employee training.")

    def create_employee_training(
        self,
        organization_id: str,
        employee_id: str,
        skill_name: str,
        target_level: int,
        title: str,
        *,
        created_by: str = "OWNER",
    ) -> dict[str, Any]:
        self._validate_training_employee(organization_id, employee_id)
        if not isinstance(skill_name, str) or not 2 <= len(skill_name.strip()) <= 80:
            raise SimulationError("Training skill names must contain 2–80 characters.")
        if type(target_level) is not int or not 1 <= target_level <= 5:
            raise SimulationError("Training target level must be an integer from 1 to 5.")
        if not isinstance(title, str) or not 4 <= len(title.strip()) <= 120:
            raise SimulationError("Training title must contain 4–120 characters.")
        if not isinstance(created_by, str) or not created_by.strip():
            raise SimulationError("created_by must be a non-empty actor ID.")

        key = self._normalize_skill_key(skill_name.strip())
        profile = self.get_employee_skill_profile(organization_id, employee_id) or {"skills": []}
        current_skill = next(
            (skill for skill in profile["skills"] if skill["key"] == key), None,
        )
        current_level = current_skill["level"] if current_skill else 0
        if target_level <= current_level:
            raise SimulationError("Training must target a level higher than the employee's current level.")

        active_training = next((
            training for training in self.list_employee_trainings(organization_id, employee_id)
            if training["skill_key"] == key
            and training["status"] in {"PLANNED", "IN_PROGRESS", "SUBMITTED_FOR_REVIEW"}
        ), None)
        if active_training is not None:
            raise SimulationError("An active training for this employee and skill already exists.")

        matched_programs = list_training_programs(skill_name.strip())
        program_snapshot = matched_programs[0] if matched_programs else None
        now = utc_iso(self.engine.simulation_time)
        training_id = f"training-{uuid.uuid4().hex[:16]}"
        training = {
            "training_id": training_id,
            "organization_id": organization_id,
            "employee_id": employee_id,
            "skill_name": skill_name.strip(),
            "skill_key": key,
            "current_level_at_creation": current_level,
            "target_level": target_level,
            "title": title.strip(),
            "program_id": program_snapshot["program_id"] if program_snapshot else None,
            "program_snapshot": program_snapshot,
            "completed_modules": {},
            "status": "PLANNED",
            "evidence": "",
            "created_by": created_by.strip(),
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "PLANNED", "at": now, "actor_id": created_by.strip()}],
        }
        self.engine.record_domain_event(
            "company.employee_training_created", {"training": training},
        )
        return deepcopy(self._get_employee_training(training_id))

    def list_employee_trainings(
        self,
        organization_id: str | None = None,
        employee_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        trainings = self._project_work_state()["employee_trainings"].values()
        results = [
            deepcopy(training) for training in trainings
            if (organization_id is None or training["organization_id"] == organization_id)
            and (employee_id is None or training["employee_id"] == employee_id)
            and (status is None or training["status"] == status.upper())
        ]
        return sorted(
            results, key=lambda training: (training["created_at"], training["training_id"]),
        )

    def start_employee_training(
        self, training_id: str, *, actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        training = self._get_employee_training(training_id)
        if training["status"] != "PLANNED":
            raise SimulationError("Only planned employee training can be started.")
        self._validate_training_employee(training["organization_id"], training["employee_id"])
        self.engine.record_domain_event(
            "company.employee_training_started",
            {"training_id": training_id, "actor_id": actor_id},
        )
        return deepcopy(self._get_employee_training(training_id))

    def complete_employee_training_module(
        self,
        training_id: str,
        employee_id: str,
        module_id: str,
        evidence: str,
    ) -> dict[str, Any]:
        training = self._get_employee_training(training_id)
        if training["status"] != "IN_PROGRESS":
            raise SimulationError("Modules can be completed only while training is in progress.")
        if employee_id != training["employee_id"]:
            raise SimulationError("Only the employee assigned to this training may complete modules.")
        if not isinstance(module_id, str) or not module_id.strip():
            raise SimulationError("A module ID is required.")
        if not isinstance(evidence, str) or not 8 <= len(evidence.strip()) <= 1000:
            raise SimulationError("Module evidence must contain 8–1000 characters.")
        program = training.get("program_snapshot")
        if program is None:
            raise SimulationError("This legacy training has no programme modules.")
        module_ids = {
            module["module_id"] for module in program.get("modules", [])
        }
        if module_id not in module_ids:
            raise SimulationError(f"Unknown module for this training: {module_id}")
        if module_id in training.get("completed_modules", {}):
            raise SimulationError("This training module has already been completed.")
        self.engine.record_domain_event(
            "company.employee_training_module_completed",
            {
                "training_id": training_id,
                "employee_id": employee_id,
                "module_id": module_id,
                "evidence": evidence.strip(),
            },
        )
        return deepcopy(self._get_employee_training(training_id))

    def get_employee_training_assessment(self, training_id: str) -> dict[str, Any]:
        """Return a read-only evidence-completeness checklist, never a semantic grade."""
        training = self._get_employee_training(training_id)
        program = training.get("program_snapshot")
        completed = training.get("completed_modules", {})
        modules = []
        required = list(program.get("modules", [])) if program else []
        for module in required:
            record = completed.get(module["module_id"])
            evidence = record.get("evidence", "") if record else ""
            modules.append({
                "module_id": module["module_id"],
                "title": module["title"],
                "completed": record is not None,
                "evidence_present": bool(evidence.strip()),
                "evidence_characters": len(evidence),
                "acceptance_criteria": list(module.get("acceptance_criteria", [])),
                "criteria_count": len(module.get("acceptance_criteria", [])),
            })
        total = len(modules)
        completed_count = sum(1 for module in modules if module["completed"])
        progress = round(completed_count / total * 100) if total else None
        final_evidence = training.get("evidence", "")
        if total and completed_count < total:
            readiness = "MODULES_INCOMPLETE"
        elif training["status"] != "SUBMITTED_FOR_REVIEW":
            readiness = "FINAL_SUBMISSION_REQUIRED"
        else:
            readiness = "READY_FOR_HUMAN_REVIEW"
        return {
            "training_id": training_id,
            "status": training["status"],
            "program_id": training.get("program_id"),
            "module_count": total,
            "completed_module_count": completed_count,
            "module_progress_percent": progress,
            "modules": modules,
            "final_evidence_present": bool(final_evidence.strip()),
            "final_evidence_characters": len(final_evidence),
            "readiness": readiness,
            "semantic_quality_assessed": False,
            "review_required": True,
            "read_only": True,
            "assessment_note": (
                "This report checks record completeness only. It does not verify that evidence "
                "is correct, authentic, sufficient, or that acceptance criteria were actually met. "
                "A human reviewer must inspect the evidence before accepting the training."
            ),
        }

    def submit_employee_training(
        self, training_id: str, employee_id: str, evidence: str,
    ) -> dict[str, Any]:
        training = self._get_employee_training(training_id)
        if training["status"] != "IN_PROGRESS":
            raise SimulationError("Only in-progress employee training can be submitted.")
        if employee_id != training["employee_id"]:
            raise SimulationError("Only the employee assigned to this training may submit it.")
        if not isinstance(evidence, str) or not 8 <= len(evidence.strip()) <= 1000:
            raise SimulationError("Training evidence must contain 8–1000 characters.")
        program = training.get("program_snapshot")
        if program is not None:
            required_modules = {
                module["module_id"] for module in program.get("modules", [])
            }
            completed_modules = set(training.get("completed_modules", {}))
            missing_modules = sorted(required_modules - completed_modules)
            if missing_modules:
                raise SimulationError(
                    "Training cannot be submitted before every programme module is completed: "
                    + ", ".join(missing_modules)
                )
        self.engine.record_domain_event(
            "company.employee_training_submitted",
            {
                "training_id": training_id,
                "employee_id": employee_id,
                "evidence": evidence.strip(),
            },
        )
        return deepcopy(self._get_employee_training(training_id))

    def get_employee_training_review_checklist(self, training_id: str) -> dict[str, Any]:
        """Build a stable, read-only checklist of curriculum acceptance criteria."""
        training = self._get_employee_training(training_id)
        program = training.get("program_snapshot")
        criteria = []
        if program is not None:
            for module in program.get("modules", []):
                for index, description in enumerate(module.get("acceptance_criteria", []), start=1):
                    criteria.append({
                        "criterion_id": f'{module["module_id"]}:C{index}',
                        "module_id": module["module_id"],
                        "module_title": module["title"],
                        "description": description,
                    })
        return {
            "training_id": training_id,
            "status": training["status"],
            "requires_criterion_review": bool(program and criteria),
            "criteria": criteria,
            "existing_results": deepcopy(training.get("review_criteria", {})),
            "read_only": True,
        }

    def review_employee_training(
        self,
        training_id: str,
        decision: str,
        *,
        reviewer_id: str = "OWNER",
        feedback: str = "",
        criterion_results: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        training = self._get_employee_training(training_id)
        decision = str(decision).upper()
        if training["status"] != "SUBMITTED_FOR_REVIEW":
            raise SimulationError("Only submitted employee training can be reviewed.")
        if decision not in {"ACCEPTED", "REJECTED"}:
            raise SimulationError("Training review decision must be ACCEPTED or REJECTED.")
        if not isinstance(reviewer_id, str) or not reviewer_id.strip():
            raise SimulationError("A reviewer ID is required.")
        if reviewer_id.strip() == training["employee_id"]:
            raise SimulationError("The employee cannot approve their own training.")
        if not isinstance(feedback, str) or len(feedback.strip()) > 1000:
            raise SimulationError("Training review feedback must be text of at most 1000 characters.")

        program = training.get("program_snapshot")
        expected_criteria = self.get_employee_training_review_checklist(training_id)["criteria"]
        normalized_results: dict[str, Any] = {}
        if decision == "ACCEPTED" and program is not None and expected_criteria:
            if not isinstance(criterion_results, dict):
                raise SimulationError("A human decision is required for every curriculum acceptance criterion.")
            expected_ids = {item["criterion_id"] for item in expected_criteria}
            if set(criterion_results) != expected_ids:
                raise SimulationError("Criterion review must contain every required criterion and no unknown IDs.")
            for item in expected_criteria:
                result = criterion_results[item["criterion_id"]]
                if isinstance(result, str):
                    status, note = result.upper(), ""
                elif isinstance(result, dict):
                    status = str(result.get("status", "")).upper()
                    note = result.get("note", "")
                else:
                    raise SimulationError("Each criterion result must be a status or a status/note object.")
                if status not in {"MET", "NOT_MET", "NEEDS_MORE_EVIDENCE"}:
                    raise SimulationError("Criterion status must be MET, NOT_MET, or NEEDS_MORE_EVIDENCE.")
                if not isinstance(note, str) or len(note.strip()) > 500:
                    raise SimulationError("Criterion notes must be text of at most 500 characters.")
                normalized_results[item["criterion_id"]] = {
                    "status": status,
                    "note": note.strip(),
                    "description": item["description"],
                    "module_id": item["module_id"],
                }
            incomplete = [
                criterion_id for criterion_id, result in normalized_results.items()
                if result["status"] != "MET"
            ]
            if incomplete:
                raise SimulationError(
                    "Training cannot be accepted until every criterion is marked MET: "
                    + ", ".join(incomplete)
                )
        elif criterion_results is not None:
            raise SimulationError("Criterion results are accepted only for curriculum-based training approval.")

        payload: dict[str, Any] = {
            "training_id": training_id,
            "decision": decision,
            "reviewer_id": reviewer_id.strip(),
            "feedback": feedback.strip(),
        }
        if normalized_results:
            payload["criterion_results"] = normalized_results
        if decision == "ACCEPTED":
            self._validate_training_employee(training["organization_id"], training["employee_id"])
            profile = self.get_employee_skill_profile(
                training["organization_id"], training["employee_id"],
            ) or {
                "organization_id": training["organization_id"],
                "employee_id": training["employee_id"],
                "skills": [],
            }
            skills = deepcopy(profile["skills"])
            existing_index = next(
                (index for index, skill in enumerate(skills)
                 if skill["key"] == training["skill_key"]),
                None,
            )
            previous_level = (
                skills[existing_index]["level"] if existing_index is not None else 0
            )
            if training["target_level"] <= previous_level:
                raise SimulationError(
                    "The training target is no longer above the employee's current skill level."
                )
            history = (
                list(skills[existing_index].get("training_history", []))
                if existing_index is not None else []
            )
            history.append(training_id)
            approved_skill = {
                "name": training["skill_name"],
                "key": training["skill_key"],
                "level": training["target_level"],
                "verified": True,
                "evidence": f'Approved training "{training["title"]}": {training["evidence"]}'[:1000],
                "source_training_id": training_id,
                "training_history": history,
            }
            if existing_index is None:
                skills.append(approved_skill)
            else:
                skills[existing_index] = approved_skill
            now = utc_iso(self.engine.simulation_time)
            payload["skill_profile"] = {
                "organization_id": training["organization_id"],
                "employee_id": training["employee_id"],
                "skills": skills,
                "updated_at": now,
                "updated_by": reviewer_id.strip(),
            }
        self.engine.record_domain_event("company.employee_training_reviewed", payload)
        return {
            "training": deepcopy(self._get_employee_training(training_id)),
            "skill_profile": (
                self.get_employee_skill_profile(
                    training["organization_id"], training["employee_id"],
                ) if decision == "ACCEPTED" else None
            ),
        }

    PERFORMANCE_REVIEW_DIMENSIONS = (
        "quality", "timeliness", "collaboration", "competency_development",
    )
    COLLABORATION_EVENT_TYPES = {
        "HANDOFF", "HELP_REQUEST", "HELP_RESPONSE", "PEER_REVIEW",
        "JOINT_CONTRIBUTION",
    }

    def _parse_performance_period(
        self, period_start: str, period_end: str,
    ) -> tuple[date, date, Any, Any]:
        try:
            start_day = date.fromisoformat(period_start)
            end_day = date.fromisoformat(period_end)
        except (TypeError, ValueError) as exc:
            raise SimulationError("Performance review dates must use YYYY-MM-DD format.") from exc
        if start_day.isoformat() != period_start or end_day.isoformat() != period_end:
            raise SimulationError("Performance review dates must use exact YYYY-MM-DD format.")
        if end_day < start_day:
            raise SimulationError("Performance review period end cannot precede its start.")
        if end_day >= self.engine.simulation_time.date():
            raise SimulationError(
                "Performance review period must be closed before the current simulation date."
            )
        start_at = parse_datetime(f"{start_day.isoformat()}T00:00:00Z")
        end_exclusive = parse_datetime(f"{(end_day + timedelta(days=1)).isoformat()}T00:00:00Z")
        return start_day, end_day, start_at, end_exclusive

    def _performance_review_employee(
        self, organization_id: str, employee_id: str,
    ) -> dict[str, Any]:
        self._organization(organization_id)
        employment = self.engine.state["entities"].get(
            f"employment-{organization_id}-{employee_id}",
        )
        if employment is None or employment.get("entity_type") != "employment":
            raise SimulationError(f"Unknown employee: {employee_id} in {organization_id}.")
        if employment.get("attributes", {}).get("employment_status") != "active_working_assignment":
            raise SimulationError("Performance reviews can be created only for active employees.")
        person = self.engine.state["entities"].get(f"agent-{employee_id}")
        if person is None or person.get("entity_type") != "person":
            raise SimulationError("A Society person record is required for a performance review.")
        return employment

    def record_employee_collaboration_event(
        self,
        work_item_id: str,
        event_type: str,
        actor_employee_id: str,
        other_employee_id: str,
        evidence: str,
        *,
        recorded_by: str = "OWNER",
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        organization_id = item["organization_id"]
        event_type = str(event_type).strip().upper()
        if event_type not in self.COLLABORATION_EVENT_TYPES:
            raise SimulationError(
                "Collaboration event type must be HANDOFF, HELP_REQUEST, "
                "HELP_RESPONSE, PEER_REVIEW or JOINT_CONTRIBUTION."
            )
        if not isinstance(actor_employee_id, str) or not actor_employee_id.strip():
            raise SimulationError("An actor employee ID is required.")
        if not isinstance(other_employee_id, str) or not other_employee_id.strip():
            raise SimulationError("A second employee ID is required.")
        actor_employee_id = actor_employee_id.strip()
        other_employee_id = other_employee_id.strip()
        if actor_employee_id == other_employee_id:
            raise SimulationError("A collaboration event requires two different employees.")
        self._performance_review_employee(organization_id, actor_employee_id)
        self._performance_review_employee(organization_id, other_employee_id)
        if not isinstance(evidence, str) or not 8 <= len(evidence.strip()) <= 1500:
            raise SimulationError("Collaboration evidence must contain 8–1500 characters.")
        if not isinstance(recorded_by, str) or not recorded_by.strip():
            raise SimulationError("recorded_by must be a non-empty actor ID.")

        now = utc_iso(self.engine.simulation_time)
        collaboration = {
            "event_id": f"collaboration-{uuid.uuid4().hex[:16]}",
            "organization_id": organization_id,
            "work_item_id": work_item_id,
            "event_type": event_type,
            "actor_employee_id": actor_employee_id,
            "other_employee_id": other_employee_id,
            "evidence": evidence.strip(),
            "recorded_by": recorded_by.strip(),
            "created_at": now,
        }
        self.engine.record_domain_event(
            "company.employee_collaboration_recorded",
            {"collaboration": collaboration},
        )
        return deepcopy(collaboration)

    def list_employee_collaboration_events(
        self,
        organization_id: str | None = None,
        employee_id: str | None = None,
        work_item_id: str | None = None,
    ) -> list[dict[str, Any]]:
        events = self._project_work_state()["collaboration_events"].values()
        results = [
            deepcopy(event) for event in events
            if (organization_id is None or event["organization_id"] == organization_id)
            and (
                employee_id is None
                or employee_id in {
                    event["actor_employee_id"], event["other_employee_id"],
                }
            )
            and (work_item_id is None or event["work_item_id"] == work_item_id)
        ]
        return sorted(
            results,
            key=lambda event: (event["created_at"], event["event_id"]),
        )

    def _employee_performance_evidence(
        self,
        organization_id: str,
        employee_id: str,
        start_at: Any,
        end_exclusive: Any,
    ) -> dict[str, Any]:
        assigned_to: dict[str, str] = {}
        due_dates: dict[str, str | None] = {}
        assigned_task_ids: set[str] = set()
        submitted_task_ids: set[str] = set()
        accepted_task_ids: set[str] = set()
        on_time_task_ids: set[str] = set()
        late_task_ids: set[str] = set()
        deadline_task_ids: set[str] = set()
        task_organizations: dict[str, str] = {}
        rework_events = 0
        failed_events = 0

        for event in self.engine.state["domain_events"]:
            event_type = event["event_type"]
            payload = event["payload"]
            occurred_at = parse_datetime(event["occurred_at"])
            work_item_id = payload.get("work_item_id")

            if event_type == "company.work_item_created":
                work_item = payload["work_item"]
                due_dates[work_item["work_item_id"]] = work_item.get("due_at")
                task_organizations[work_item["work_item_id"]] = work_item["organization_id"]
                continue

            if work_item_id is None:
                continue
            if event_type == "company.work_item_assigned":
                if task_organizations.get(work_item_id) == organization_id:
                    assigned_to[work_item_id] = payload["assignee_id"]
                    if (
                        payload["assignee_id"] == employee_id
                        and start_at <= occurred_at < end_exclusive
                    ):
                        assigned_task_ids.add(work_item_id)
                continue

            current_assignee = assigned_to.get(work_item_id)
            if current_assignee != employee_id:
                continue
            if not start_at <= occurred_at < end_exclusive:
                continue

            if event_type == "company.work_item_submitted":
                if payload.get("actor_id") == employee_id:
                    submitted_task_ids.add(work_item_id)
            elif event_type == "company.work_item_reviewed":
                decision = payload.get("decision")
                if decision == "ACCEPTED":
                    accepted_task_ids.add(work_item_id)
                    due_at = due_dates.get(work_item_id)
                    if due_at:
                        deadline_task_ids.add(work_item_id)
                        if occurred_at <= parse_datetime(due_at):
                            on_time_task_ids.add(work_item_id)
                        else:
                            late_task_ids.add(work_item_id)
                elif decision == "CHANGES_REQUESTED":
                    rework_events += 1
            elif event_type == "company.work_item_completed":
                accepted_task_ids.add(work_item_id)
                due_at = due_dates.get(work_item_id)
                if due_at:
                    deadline_task_ids.add(work_item_id)
                    if occurred_at <= parse_datetime(due_at):
                        on_time_task_ids.add(work_item_id)
                    else:
                        late_task_ids.add(work_item_id)
            elif event_type == "company.work_item_failed":
                if payload.get("actor_id") == employee_id:
                    failed_events += 1

        accepted_count = len(accepted_task_ids)
        decision_count = accepted_count + rework_events
        acceptance_rate = (
            round(accepted_count * 100 / decision_count, 1)
            if decision_count else None
        )
        on_time_rate = (
            round(len(on_time_task_ids) * 100 / len(deadline_task_ids), 1)
            if deadline_task_ids else None
        )

        previous_levels: dict[str, tuple[int, str]] = {}
        skill_improvements: dict[str, dict[str, Any]] = {}
        for event in self.engine.state["domain_events"]:
            event_type = event["event_type"]
            payload = event["payload"]
            profile = None
            if event_type == "company.employee_skill_profile_set":
                profile = payload.get("profile")
            elif event_type == "company.employee_training_reviewed":
                profile = payload.get("skill_profile")
            if profile is None or (
                profile.get("organization_id") != organization_id
                or profile.get("employee_id") != employee_id
            ):
                continue

            occurred_at = parse_datetime(event["occurred_at"])
            for skill in profile.get("skills", []):
                key = skill.get("key") or self._normalize_skill_key(skill.get("name", ""))
                old_level = previous_levels.get(key, (0, ""))[0]
                level = skill.get("level", 0)
                if (
                    start_at <= occurred_at < end_exclusive
                    and skill.get("verified") is True
                    and type(level) is int
                    and level > old_level
                ):
                    entry = skill_improvements.setdefault(
                        key,
                        {"name": skill.get("name", key), "starting_level": old_level, "latest_level": level},
                    )
                    entry["latest_level"] = max(entry["latest_level"], level)
                previous_levels[key] = (
                    level if type(level) is int else old_level,
                    skill.get("name", key),
                )

        accepted_trainings = [
            training for training in self.list_employee_trainings(organization_id, employee_id)
            if training.get("status") == "ACCEPTED"
            and training.get("reviewed_at")
            and start_at <= parse_datetime(training["reviewed_at"]) < end_exclusive
        ]
        training_level_gain = sum(
            max(0, training["target_level"] - training["current_level_at_creation"])
            for training in accepted_trainings
        )
        collaboration_events = [
            event for event in self.list_employee_collaboration_events(
                organization_id, employee_id,
            )
            if start_at <= parse_datetime(event["created_at"]) < end_exclusive
        ]
        collaboration_counts = {
            "handoffs_given": 0,
            "handoffs_received": 0,
            "help_requests_sent": 0,
            "help_requests_received": 0,
            "help_responses_given": 0,
            "help_responses_received": 0,
            "peer_reviews_given": 0,
            "peer_reviews_received": 0,
            "joint_work_contributions": 0,
        }
        collaboration_details = []
        for activity in collaboration_events:
            kind = activity["event_type"]
            actor_id = activity["actor_employee_id"]
            other_id = activity["other_employee_id"]
            is_actor = actor_id == employee_id
            if kind == "HANDOFF":
                collaboration_counts[
                    "handoffs_given" if is_actor else "handoffs_received"
                ] += 1
            elif kind == "HELP_REQUEST":
                collaboration_counts[
                    "help_requests_sent" if is_actor else "help_requests_received"
                ] += 1
            elif kind == "HELP_RESPONSE":
                collaboration_counts[
                    "help_responses_given" if is_actor else "help_responses_received"
                ] += 1
            elif kind == "PEER_REVIEW":
                collaboration_counts[
                    "peer_reviews_given" if is_actor else "peer_reviews_received"
                ] += 1
            elif kind == "JOINT_CONTRIBUTION":
                collaboration_counts["joint_work_contributions"] += 1
            collaboration_details.append({
                "created_at": activity["created_at"],
                "event_type": kind,
                "work_item_id": activity["work_item_id"],
                "colleague_id": other_id if is_actor else actor_id,
                "direction": (
                    "JOINT" if kind == "JOINT_CONTRIBUTION"
                    else "GIVEN" if is_actor else "RECEIVED"
                ),
                "evidence": activity["evidence"],
                "recorded_by": activity["recorded_by"],
            })
        return {
            "tasks_assigned_in_period": len(assigned_task_ids),
            "tasks_submitted_in_period": len(submitted_task_ids),
            "tasks_accepted_in_period": accepted_count,
            "rework_requests_in_period": rework_events,
            "failed_attempts_in_period": failed_events,
            "accepted_on_time": len(on_time_task_ids),
            "accepted_late": len(late_task_ids),
            "accepted_with_deadline": len(deadline_task_ids),
            "on_time_rate_pct": on_time_rate,
            "acceptance_rate_pct": acceptance_rate,
            "accepted_trainings_in_period": len(accepted_trainings),
            "training_skill_level_gain": training_level_gain,
            "verified_skills_improved": [
                {
                    "name": item["name"],
                    "starting_level": item["starting_level"],
                    "latest_level": item["latest_level"],
                    "level_gain": item["latest_level"] - item["starting_level"],
                }
                for _, item in sorted(skill_improvements.items())
            ],
            "collaboration_data_available": bool(collaboration_events),
            "collaboration_events_in_period": len(collaboration_events),
            "collaboration_metrics": collaboration_counts,
            "collaboration_events": collaboration_details,
            "collaboration_data_note": (
                "Recorded collaboration events are supporting evidence, not an automatic score; "
                "the evaluator must assess context and quality."
                if collaboration_events else
                "No collaboration events were recorded for this employee in the selected period."
            ),
        }

    def get_employee_performance_evidence(
        self,
        organization_id: str,
        employee_id: str,
        period_start: str,
        period_end: str,
    ) -> dict[str, Any]:
        self._performance_review_employee(organization_id, employee_id)
        _, _, start_at, end_exclusive = self._parse_performance_period(
            period_start, period_end,
        )
        return self._employee_performance_evidence(
            organization_id, employee_id, start_at, end_exclusive,
        )

    def get_department_efficiency_report(
        self, period_start: str, period_end: str,
        organization_id: str | None = None,
    ) -> dict[str, Any]:
        """Return read-only workload, delivery and verified-skill coverage by department."""
        start_day, end_day, start_at, end_exclusive = self._parse_performance_period(
            period_start, period_end,
        )
        organizations = [
            entity for entity in self.engine.state["entities"].values()
            if entity.get("entity_type") == "organization"
            and (
                organization_id is None
                or entity.get("attributes", {}).get("organization_id") == organization_id
            )
        ]
        if organization_id is not None and not organizations:
            raise SimulationError(f"Unknown organization: {organization_id}")

        work_state = self._project_work_state()
        profiles = work_state["employee_skill_profiles"]
        departments: dict[tuple[str, str], dict[str, Any]] = {}
        employee_rows = []
        active_employee_ids: set[tuple[str, str]] = set()
        for organization in sorted(organizations, key=lambda item: item["entity_id"]):
            org_id = organization.get("attributes", {}).get("organization_id")
            if not org_id:
                continue
            employments = [
                entity for entity in self.engine.state["entities"].values()
                if entity.get("entity_type") == "employment"
                and entity["entity_id"].startswith(f"employment-{org_id}-")
                and entity.get("attributes", {}).get("employment_status") == "active_working_assignment"
            ]
            for employment in sorted(employments, key=lambda item: item["entity_id"]):
                attrs = employment["attributes"]
                employee_id = attrs.get("employee_id")
                person = self.engine.state["entities"].get(f"agent-{employee_id}") if employee_id else None
                if person is None:
                    continue
                department = attrs.get("department") or "Unassigned"
                evidence = self._employee_performance_evidence(
                    org_id, employee_id, start_at, end_exclusive,
                )
                profile = profiles.get(f"{org_id}:{employee_id}", {})
                verified_skills = sorted({
                    skill.get("name", skill.get("key", ""))
                    for skill in profile.get("skills", [])
                    if skill.get("verified") is True and skill.get("name", skill.get("key"))
                })
                metrics = {
                    "tasks_assigned": evidence["tasks_assigned_in_period"],
                    "tasks_submitted": evidence["tasks_submitted_in_period"],
                    "tasks_accepted": evidence["tasks_accepted_in_period"],
                    "rework_requests": evidence["rework_requests_in_period"],
                    "failed_attempts": evidence["failed_attempts_in_period"],
                    "accepted_on_time": evidence["accepted_on_time"],
                    "accepted_late": evidence["accepted_late"],
                    "accepted_with_deadline": evidence["accepted_with_deadline"],
                }
                row = {
                    "organization_id": org_id,
                    "employee_id": employee_id,
                    "display_name": person.get("attributes", {}).get("display_name")
                    or person.get("attributes", {}).get("name") or employee_id,
                    "department": department,
                    **metrics,
                    "on_time_rate_pct": evidence["on_time_rate_pct"],
                    "verified_skill_count": len(verified_skills),
                    "verified_skills": verified_skills,
                }
                employee_rows.append(row)
                active_employee_ids.add((org_id, employee_id))
                key = (org_id, department)
                dept = departments.setdefault(key, {
                    "organization_id": org_id,
                    "department": department,
                    "active_employees": 0,
                    "employees_with_verified_skills": 0,
                    "verified_skill_records": 0,
                    **{name: 0 for name in metrics},
                })
                dept["active_employees"] += 1
                dept["employees_with_verified_skills"] += int(bool(verified_skills))
                dept["verified_skill_records"] += len(verified_skills)
                for name, value in metrics.items():
                    dept[name] += value

        for item in work_state["work_items"].values():
            key = (item.get("organization_id"), item.get("department") or "Unassigned")
            dept = departments.get(key)
            if dept is None:
                continue
            if item.get("status") in {"OPEN", "ASSIGNED", "IN_PROGRESS", "SUBMITTED_FOR_REVIEW", "FAILED", "CHANGES_REQUESTED"}:
                dept.setdefault("current_backlog", 0)
                dept["current_backlog"] += 1
                due_at = item.get("due_at")
                if due_at and parse_datetime(due_at) < self.engine.simulation_time:
                    dept.setdefault("current_overdue_backlog", 0)
                    dept["current_overdue_backlog"] += 1

        department_rows = []
        for key in sorted(departments):
            row = departments[key]
            row.setdefault("current_backlog", 0)
            row.setdefault("current_overdue_backlog", 0)
            row["on_time_rate_pct"] = (
                round(row["accepted_on_time"] * 100 / row["accepted_with_deadline"], 1)
                if row["accepted_with_deadline"] else None
            )
            row["skill_coverage_pct"] = (
                round(row["employees_with_verified_skills"] * 100 / row["active_employees"], 1)
                if row["active_employees"] else None
            )
            department_rows.append(row)

        return {
            "period_start": start_day.isoformat(),
            "period_end": end_day.isoformat(),
            "organization_id": organization_id or "ALL",
            "active_employees": len(employee_rows),
            "by_department": department_rows,
            "by_employee": sorted(
                employee_rows, key=lambda row: (
                    row["organization_id"], row["department"], row["display_name"], row["employee_id"],
                ),
            ),
            "interpretation_note": (
                "This is a descriptive report, not a productivity score. Task counts depend on "
                "assignment volume and task difficulty. Skill coverage counts only verified skills "
                "in the current profile; it does not prove that a skill was used during this period. "
                "Backlog values are a current snapshot, while task metrics refer to the selected period."
            ),
            "read_only": True,
        }

    def get_skill_gap_report(
        self, organization_id: str | None = None,
    ) -> dict[str, Any]:
        """Compare open work requirements with active employees' verified skills."""
        state = self._project_work_state()
        active_statuses = {"OPEN", "ASSIGNED", "FAILED", "CHANGES_REQUESTED"}
        organizations = [
            entity for entity in self.engine.state["entities"].values()
            if entity.get("entity_type") == "organization"
            and (
                organization_id is None
                or entity.get("attributes", {}).get("organization_id") == organization_id
            )
        ]
        if organization_id is not None and not organizations:
            raise SimulationError(f"Unknown organization: {organization_id}")

        department_employees: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for organization in organizations:
            org_id = organization.get("attributes", {}).get("organization_id")
            if not org_id:
                continue
            for employment in self.engine.state["entities"].values():
                if employment.get("entity_type") != "employment":
                    continue
                attrs = employment.get("attributes", {})
                employee_id = attrs.get("employee_id")
                if (
                    not employee_id
                    or not employment["entity_id"].startswith(f"employment-{org_id}-")
                    or attrs.get("employment_status") != "active_working_assignment"
                ):
                    continue
                person = self.engine.state["entities"].get(f"agent-{employee_id}")
                if person is None or person.get("entity_type") != "person":
                    continue
                department = attrs.get("department") or "Unassigned"
                profile = state["employee_skill_profiles"].get(
                    f"{org_id}:{employee_id}", {},
                )
                skills = {skill["key"]: skill for skill in profile.get("skills", [])}
                department_employees.setdefault((org_id, department), []).append({
                    "employee_id": employee_id,
                    "display_name": (
                        person.get("attributes", {}).get("display_name")
                        or person.get("attributes", {}).get("name") or employee_id
                    ),
                    "skills": skills,
                })

        skill_usage: dict[tuple[str, str, str], dict[str, Any]] = {}
        department_task_counts: dict[tuple[str, str], dict[str, int]] = {}
        open_items = [
            item for item in state["work_items"].values()
            if item.get("status") in active_statuses
            and (organization_id is None or item.get("organization_id") == organization_id)
        ]
        for item in open_items:
            org_id = item["organization_id"]
            department = item.get("department") or "Unassigned"
            dept_key = (org_id, department)
            counts = department_task_counts.setdefault(
                dept_key, {"open_tasks": 0, "tasks_with_requirements": 0, "tasks_without_requirements": 0},
            )
            counts["open_tasks"] += 1
            requirements = item.get("required_skills", [])
            counts["tasks_with_requirements" if requirements else "tasks_without_requirements"] += 1
            for requirement in requirements:
                key = (org_id, department, requirement["key"])
                skill = skill_usage.setdefault(key, {
                    "organization_id": org_id,
                    "department": department,
                    "skill": requirement["name"],
                    "required_task_count": 0,
                    "highest_required_level": 1,
                })
                skill["required_task_count"] += 1
                skill["highest_required_level"] = max(
                    skill["highest_required_level"], requirement["min_level"],
                )

        skill_rows = []
        for key in sorted(skill_usage):
            row = skill_usage[key]
            employees = department_employees.get((key[0], key[1]), [])
            qualified = []
            missing = []
            unverified = []
            insufficient = []
            for employee in employees:
                skill = employee["skills"].get(key[2])
                if skill is not None and skill.get("verified") is True and skill.get("level", 0) >= row["highest_required_level"]:
                    qualified.append(employee["employee_id"])
                elif skill is None:
                    missing.append(employee["employee_id"])
                elif skill.get("verified") is not True:
                    unverified.append(employee["employee_id"])
                else:
                    insufficient.append({
                        "employee_id": employee["employee_id"],
                        "current_level": skill.get("level"),
                        "required_level": row["highest_required_level"],
                    })
            row.update({
                "active_employee_count": len(employees),
                "qualified_employee_count": len(qualified),
                "qualified_employee_ids": sorted(qualified),
                "missing_employee_ids": sorted(missing),
                "unverified_employee_ids": sorted(unverified),
                "insufficient_level_employees": sorted(
                    insufficient, key=lambda value: value["employee_id"],
                ),
                "coverage_pct": round(len(qualified) * 100 / len(employees), 1) if employees else None,
                "gap": not bool(qualified),
            })
            skill_rows.append(row)

        department_rows = []
        for key in sorted(set(department_task_counts) | set(department_employees)):
            counts = department_task_counts.get(
                key, {"open_tasks": 0, "tasks_with_requirements": 0, "tasks_without_requirements": 0},
            )
            employees = department_employees.get(key, [])
            skills = [row for row in skill_rows if (row["organization_id"], row["department"]) == key]
            department_rows.append({
                "organization_id": key[0],
                "department": key[1],
                **counts,
                "active_employees": len(employees),
                "required_skill_count": len(skills),
                "skills_without_qualified_employee": sum(row["gap"] for row in skills),
                "skills_with_partial_coverage": sum(
                    1 for row in skills
                    if row["qualified_employee_count"] > 0
                    and row["qualified_employee_count"] < row["active_employee_count"]
                ),
            })

        employee_rows = []
        for key in sorted(department_employees):
            org_id, department = key
            employees = department_employees[key]
            required = [row for row in skill_rows if (row["organization_id"], row["department"]) == key]
            for employee in employees:
                gaps = []
                for skill_row in required:
                    skill = employee["skills"].get(self._normalize_skill_key(skill_row["skill"]))
                    if skill is None:
                        gaps.append({"skill": skill_row["skill"], "status": "MISSING", "required_level": skill_row["highest_required_level"]})
                    elif skill.get("verified") is not True:
                        gaps.append({"skill": skill_row["skill"], "status": "UNVERIFIED", "required_level": skill_row["highest_required_level"], "current_level": skill.get("level")})
                    elif skill.get("level", 0) < skill_row["highest_required_level"]:
                        gaps.append({"skill": skill_row["skill"], "status": "INSUFFICIENT_LEVEL", "required_level": skill_row["highest_required_level"], "current_level": skill.get("level")})
                employee_rows.append({
                    "organization_id": org_id,
                    "department": department,
                    "employee_id": employee["employee_id"],
                    "display_name": employee["display_name"],
                    "required_skill_count": len(required),
                    "skill_gaps": gaps,
                    "gap_count": len(gaps),
                })

        return {
            "organization_id": organization_id or "ALL",
            "open_task_statuses": sorted(active_statuses),
            "open_task_count": len(open_items),
            "by_department": department_rows,
            "by_skill": skill_rows,
            "by_employee": sorted(
                employee_rows,
                key=lambda row: (row["organization_id"], row["department"], row["display_name"], row["employee_id"]),
            ),
            "interpretation_note": (
                "Only active employees and currently open tasks are included. Qualification requires a verified "
                "skill at or above the highest required level among open tasks in that department. A missing or "
                "unverified profile entry is not proof that the employee lacks the real-world ability. This report "
                "does not assign work, change profiles, start training or alter HR/runtime."
            ),
            "read_only": True,
        }

    def get_training_program_catalog(self, skill_name: str | None = None) -> dict[str, Any]:
        """Return read-only training curricula with exercises and acceptance criteria."""
        programs = list_training_programs(skill_name)
        return {
            "programs": programs,
            "program_count": len(programs),
            "read_only": True,
            "interpretation_note": (
                "Catalogue entries are templates only. Listing them does not create, start, "
                "assign or complete training and does not change employee profiles."
            ),
        }

    def get_skill_training_recommendations(
        self, organization_id: str | None = None,
    ) -> dict[str, Any]:
        """Suggest training or evidence verification; never creates training records."""
        report = self.get_skill_gap_report(organization_id)
        recommendations = []
        for employee in report["by_employee"]:
            for gap in employee["skill_gaps"]:
                status = gap["status"]
                skill_key = self._normalize_skill_key(gap["skill"])
                active_training = next((
                    training for training in self.list_employee_trainings(
                        employee["organization_id"], employee["employee_id"],
                    )
                    if training["skill_key"] == skill_key
                    and training["status"] in {"PLANNED", "IN_PROGRESS", "SUBMITTED_FOR_REVIEW"}
                ), None)
                if active_training is not None:
                    action = "TRAINING_ALREADY_ACTIVE"
                    target_level = active_training["target_level"]
                    title = active_training["title"]
                    rationale = (
                        f'Istnieje już aktywne szkolenie {active_training["training_id"]} '
                        f'o statusie {active_training["status"]}; nie twórz duplikatu.'
                    )
                elif status == "UNVERIFIED":
                    action = "VERIFY_EXISTING_SKILL"
                    target_level = gap.get("current_level")
                    title = f'Weryfikacja kompetencji: {gap["skill"]}'
                    rationale = (
                        "Profil zawiera kompetencję, ale nie jest zweryfikowany. "
                        "Najpierw sprawdź dowody; samo szkolenie nie zastępuje weryfikacji."
                    )
                else:
                    action = "PROPOSE_TRAINING"
                    target_level = gap["required_level"]
                    title = f'Szkolenie: {gap["skill"]} — poziom {target_level}'
                    rationale = (
                        "Wymaganie otwartych zadań nie jest spełnione przez zweryfikowany profil. "
                        "Proponowany poziom docelowy odpowiada najwyższemu wymaganiu w dziale."
                    )
                matched_programs = list_training_programs(gap["skill"])
                recommendations.append({
                    "training_program": matched_programs[0] if matched_programs else None,
                    "organization_id": employee["organization_id"],
                    "department": employee["department"],
                    "employee_id": employee["employee_id"],
                    "display_name": employee["display_name"],
                    "skill": gap["skill"],
                    "gap_status": status,
                    "action": action,
                    "current_level": gap.get("current_level", 0),
                    "required_level": gap["required_level"],
                    "suggested_target_level": target_level,
                    "suggested_title": title,
                    "active_training_id": active_training["training_id"] if active_training else None,
                    "active_training_status": active_training["status"] if active_training else None,
                    "rationale": rationale,
                    "requires_operator_approval": action != "TRAINING_ALREADY_ACTIVE",
                })
        recommendations.sort(key=lambda row: (
            row["organization_id"], row["department"], row["employee_id"],
            row["skill"].casefold(), row["action"],
        ))
        return {
            "organization_id": report["organization_id"],
            "recommendations": recommendations,
            "recommendation_count": len(recommendations),
            "training_proposals": sum(
                row["action"] == "PROPOSE_TRAINING" for row in recommendations
            ),
            "verification_proposals": sum(
                row["action"] == "VERIFY_EXISTING_SKILL" for row in recommendations
            ),
            "already_training": sum(
                row["action"] == "TRAINING_ALREADY_ACTIVE" for row in recommendations
            ),
            "interpretation_note": (
                "Suggestions are read-only. No training record is created and no employee profile, "
                "assignment, HR record or runtime state is changed. An operator must review each "
                "suggestion before using create_employee_training or the existing skill verification workflow."
            ),
            "read_only": True,
        }

    def get_collaboration_report(
        self, period_start: str, period_end: str,
        organization_id: str | None = None,
    ) -> dict[str, Any]:
        """Return period-bounded collaboration evidence by employee and department."""
        start_day, end_day, start_at, end_exclusive = self._parse_performance_period(
            period_start, period_end,
        )
        organizations = [
            entity for entity in self.engine.state["entities"].values()
            if entity.get("entity_type") == "organization"
            and (organization_id is None or entity.get("attributes", {}).get("organization_id") == organization_id)
        ]
        if organization_id is not None and not organizations:
            raise SimulationError(f"Unknown organization: {organization_id}")
        employee_rows = []
        department_totals = {}
        totals = Counter()
        for organization in sorted(organizations, key=lambda item: item["entity_id"]):
            org_id = organization["attributes"].get("organization_id")
            if not org_id:
                continue
            employments = [
                entity for entity in self.engine.state["entities"].values()
                if entity.get("entity_type") == "employment"
                and entity["entity_id"].startswith(f"employment-{org_id}-")
                and entity.get("attributes", {}).get("employment_status") == "active_working_assignment"
            ]
            for employment in sorted(employments, key=lambda item: item["entity_id"]):
                attrs = employment["attributes"]
                employee_id = attrs.get("employee_id")
                if not employee_id or f"agent-{employee_id}" not in self.engine.state["entities"]:
                    continue
                evidence = self._employee_performance_evidence(org_id, employee_id, start_at, end_exclusive)
                metrics = evidence["collaboration_metrics"]
                person = self.engine.state["entities"].get(f"agent-{employee_id}", {})
                person_attrs = person.get("attributes", {})
                row = {
                    "organization_id": org_id, "employee_id": employee_id,
                    "display_name": person_attrs.get("display_name") or person_attrs.get("name") or employee_id,
                    "department": attrs.get("department") or "Unassigned",
                    "role": attrs.get("role") or "",
                    "events_in_period": evidence["collaboration_events_in_period"],
                    "metrics": metrics,
                }
                employee_rows.append(row)
                department = row["department"]
                dept = department_totals.setdefault(department, {
                    "department": department, "employees": 0, "employees_with_events": 0,
                    "events_in_period": 0, "metrics": Counter(),
                })
                dept["employees"] += 1
                dept["employees_with_events"] += int(row["events_in_period"] > 0)
                dept["events_in_period"] += row["events_in_period"]
                for key, value in metrics.items():
                    dept["metrics"][key] += value
                    totals[key] += value
        department_rows = []
        for department in sorted(department_totals):
            row = department_totals[department]
            row["metrics"] = dict(row["metrics"])
            department_rows.append(row)
        return {
            "period_start": start_day.isoformat(), "period_end": end_day.isoformat(),
            "organization_id": organization_id or "ALL",
            "active_employees": len(employee_rows),
            "employees_with_events": sum(row["events_in_period"] > 0 for row in employee_rows),
            "events_in_period": sum(row["events_in_period"] for row in employee_rows) // 2,
            "metrics": dict(totals), "by_department": department_rows,
            "by_employee": employee_rows,
            "interpretation_note": "Counts describe documented activity, not collaboration quality. Each event involves two employees; totals are reported once per event.",
            "read_only": True,
        }
    def compare_collaboration_periods(
        self, first_start: str, first_end: str, second_start: str, second_end: str,
        organization_id: str | None = None,
    ) -> dict[str, Any]:
        first = self.get_collaboration_report(first_start, first_end, organization_id)
        second = self.get_collaboration_report(second_start, second_end, organization_id)
        metric_names = sorted(set(first["metrics"]) | set(second["metrics"]))
        metric_changes = {
            name: second["metrics"].get(name, 0) - first["metrics"].get(name, 0)
            for name in metric_names
        }
        def index_rows(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
            return {row[key]: row for row in rows}
        first_departments = index_rows(first["by_department"], "department")
        second_departments = index_rows(second["by_department"], "department")
        department_changes = []
        for name in sorted(set(first_departments) | set(second_departments)):
            before = first_departments.get(name, {})
            after = second_departments.get(name, {})
            before_metrics = before.get("metrics", {})
            after_metrics = after.get("metrics", {})
            department_changes.append({
                "department": name,
                "events_change": after.get("events_in_period", 0) - before.get("events_in_period", 0),
                "employees_with_events_change": after.get("employees_with_events", 0) - before.get("employees_with_events", 0),
                "metric_changes": {
                    metric: after_metrics.get(metric, 0) - before_metrics.get(metric, 0)
                    for metric in sorted(set(before_metrics) | set(after_metrics))
                },
            })
        first_employees = index_rows(first["by_employee"], "employee_id")
        second_employees = index_rows(second["by_employee"], "employee_id")
        employee_changes = []
        for employee_id in sorted(set(first_employees) | set(second_employees)):
            before = first_employees.get(employee_id, {})
            after = second_employees.get(employee_id, {})
            before_metrics = before.get("metrics", {})
            after_metrics = after.get("metrics", {})
            employee_changes.append({
                "employee_id": employee_id,
                "display_name": after.get("display_name") or before.get("display_name") or employee_id,
                "department": after.get("department") or before.get("department") or "Unassigned",
                "events_change": after.get("events_in_period", 0) - before.get("events_in_period", 0),
                "metric_changes": {
                    metric: after_metrics.get(metric, 0) - before_metrics.get(metric, 0)
                    for metric in sorted(set(before_metrics) | set(after_metrics))
                },
            })
        return {
            "organization_id": organization_id or "ALL",
            "first_period": first, "second_period": second,
            "events_change": second["events_in_period"] - first["events_in_period"],
            "employees_with_events_change": second["employees_with_events"] - first["employees_with_events"],
            "metric_changes": metric_changes,
            "by_department": department_changes,
            "by_employee": employee_changes,
            "interpretation_note": "Changes compare recorded event counts only. Higher counts do not necessarily mean better collaboration or performance.",
            "read_only": True,
        }
    def create_employee_performance_review(
        self,
        organization_id: str,
        employee_id: str,
        period_start: str,
        period_end: str,
        *,
        created_by: str = "OWNER",
    ) -> dict[str, Any]:
        self._performance_review_employee(organization_id, employee_id)
        start_day, end_day, start_at, end_exclusive = self._parse_performance_period(
            period_start, period_end,
        )
        if not isinstance(created_by, str) or not created_by.strip():
            raise SimulationError("created_by must be a non-empty actor ID.")
        for review in self.list_employee_performance_reviews(organization_id, employee_id):
            if (
                review["period_start"] == start_day.isoformat()
                and review["period_end"] == end_day.isoformat()
                and review["status"] != "REJECTED"
            ):
                raise SimulationError("A non-rejected performance review already exists for this period.")

        metrics = self._employee_performance_evidence(
            organization_id, employee_id, start_at, end_exclusive,
        )
        employment = self.engine.state["entities"][
            f"employment-{organization_id}-{employee_id}"
        ]
        person = self.engine.state["entities"][f"agent-{employee_id}"]
        now = utc_iso(self.engine.simulation_time)
        review_id = f"performance-review-{uuid.uuid4().hex[:16]}"
        review = {
            "review_id": review_id,
            "organization_id": organization_id,
            "employee_id": employee_id,
            "display_name": (
                person.get("attributes", {}).get("display_name")
                or person.get("attributes", {}).get("name")
                or employee_id
            ),
            "department": employment["attributes"].get("department", ""),
            "role": employment["attributes"].get("role", ""),
            "period_start": start_day.isoformat(),
            "period_end": end_day.isoformat(),
            "metrics_snapshot": metrics,
            "ratings": None,
            "evidence": {},
            "overall_score": None,
            "status": "DRAFT",
            "created_by": created_by.strip(),
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "DRAFT", "at": now, "actor_id": created_by.strip()}],
        }
        self.engine.record_domain_event(
            "company.employee_performance_review_created", {"review": review},
        )
        return deepcopy(self._project_work_state()["performance_reviews"][review_id])

    def _get_employee_performance_review(self, review_id: str) -> dict[str, Any]:
        review = self._project_work_state()["performance_reviews"].get(review_id)
        if review is None:
            raise SimulationError(f"Unknown employee performance review: {review_id}")
        return review

    def list_employee_performance_reviews(
        self,
        organization_id: str | None = None,
        employee_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        reviews = self._project_work_state()["performance_reviews"].values()
        results = [
            deepcopy(review) for review in reviews
            if (organization_id is None or review["organization_id"] == organization_id)
            and (employee_id is None or review["employee_id"] == employee_id)
            and (status is None or review["status"] == status.upper())
        ]
        return sorted(
            results, key=lambda review: (
                review["period_start"], review["period_end"],
                review["organization_id"], review["employee_id"], review["review_id"],
            ),
        )

    def submit_employee_performance_review(
        self,
        review_id: str,
        ratings: dict[str, Any],
        evidence: dict[str, Any],
        *,
        evaluator_id: str = "OWNER",
    ) -> dict[str, Any]:
        review = self._get_employee_performance_review(review_id)
        if review["status"] != "DRAFT":
            raise SimulationError("Only draft performance reviews can be submitted.")
        if not isinstance(evaluator_id, str) or not evaluator_id.strip():
            raise SimulationError("An evaluator ID is required.")
        if evaluator_id.strip() == review["employee_id"]:
            raise SimulationError("Employees cannot evaluate their own performance review.")
        self._performance_review_employee(
            review["organization_id"], evaluator_id.strip(),
        )
        if not isinstance(ratings, dict) or set(ratings) != set(self.PERFORMANCE_REVIEW_DIMENSIONS):
            raise SimulationError(
                "Ratings must contain exactly quality, timeliness, collaboration and competency_development."
            )
        for dimension in self.PERFORMANCE_REVIEW_DIMENSIONS:
            value = ratings[dimension]
            if type(value) is not int or not 1 <= value <= 5:
                raise SimulationError(f"Rating {dimension} must be an integer from 1 to 5.")
        if not isinstance(evidence, dict) or set(evidence) != set(self.PERFORMANCE_REVIEW_DIMENSIONS):
            raise SimulationError("Evidence must contain a note for each of the four review dimensions.")
        for dimension in self.PERFORMANCE_REVIEW_DIMENSIONS:
            note = evidence[dimension]
            if not isinstance(note, str) or not 8 <= len(note.strip()) <= 1500:
                raise SimulationError(
                    f"Evidence for {dimension} must contain 8–1500 characters."
                )

        overall_score = round(
            sum(ratings[dimension] for dimension in self.PERFORMANCE_REVIEW_DIMENSIONS)
            / len(self.PERFORMANCE_REVIEW_DIMENSIONS),
            2,
        )
        self.engine.record_domain_event(
            "company.employee_performance_review_submitted",
            {
                "review_id": review_id,
                "ratings": {key: ratings[key] for key in self.PERFORMANCE_REVIEW_DIMENSIONS},
                "evidence": {key: evidence[key].strip() for key in self.PERFORMANCE_REVIEW_DIMENSIONS},
                "overall_score": overall_score,
                "evaluator_id": evaluator_id.strip(),
            },
        )
        return deepcopy(self._get_employee_performance_review(review_id))

    def finalize_employee_performance_review(
        self,
        review_id: str,
        decision: str,
        *,
        reviewer_id: str = "OWNER",
        feedback: str = "",
    ) -> dict[str, Any]:
        review = self._get_employee_performance_review(review_id)
        if review["status"] != "SUBMITTED_FOR_REVIEW":
            raise SimulationError("Only submitted performance reviews can be finalized.")
        decision = str(decision).upper()
        if decision not in {"ACCEPTED", "REJECTED"}:
            raise SimulationError("Performance review decision must be ACCEPTED or REJECTED.")
        if not isinstance(reviewer_id, str) or not reviewer_id.strip():
            raise SimulationError("A reviewer ID is required.")
        if reviewer_id.strip() == review["employee_id"]:
            raise SimulationError("Employees cannot finalize their own performance review.")
        if reviewer_id.strip() != "OWNER":
            raise SimulationError("Only OWNER may accept or reject a performance review.")
        if not isinstance(feedback, str) or len(feedback.strip()) > 1000:
            raise SimulationError("Review feedback must be text of at most 1000 characters.")
        self.engine.record_domain_event(
            "company.employee_performance_review_finalized",
            {
                "review_id": review_id,
                "decision": decision,
                "reviewer_id": reviewer_id.strip(),
                "feedback": feedback.strip(),
            },
        )
        return deepcopy(self._get_employee_performance_review(review_id))

    def set_work_item_required_skills(
        self,
        work_item_id: str,
        requirements: list[dict[str, Any]],
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        self._validate_government_source(item)
        if item["status"] not in {"OPEN", "ASSIGNED", "FAILED", "CHANGES_REQUESTED"}:
            raise SimulationError("Required skills can be changed only before work starts.")
        normalized = self._normalize_skill_requirements(requirements)
        self.engine.record_domain_event(
            "company.work_item_required_skills_set",
            {
                "work_item_id": work_item_id,
                "required_skills": normalized,
                "actor_id": actor_id,
            },
        )
        return deepcopy(self._get_work_item(work_item_id))

    def suggest_work_item_assignees(
        self, work_item_id: str,
    ) -> list[dict[str, Any]]:
        item = self._get_work_item(work_item_id)
        if item["status"] not in {"OPEN", "ASSIGNED", "FAILED", "CHANGES_REQUESTED"}:
            raise SimulationError(
                "Assignee suggestions are available only for open, assigned, failed or revision-requested tasks."
            )
        organization = self._organization(item["organization_id"])
        if str(organization["attributes"].get("agents_enabled", "")).lower() != "true":
            return []

        work_items = self.list_work_items(item["organization_id"])
        skill_profiles = self._project_work_state()["employee_skill_profiles"]
        candidates = []
        for entity in self.engine.state["entities"].values():
            if entity.get("entity_type") != "employment":
                continue
            attrs = entity.get("attributes", {})
            employee_id = attrs.get("employee_id")
            if not employee_id or not entity["entity_id"].startswith(
                f'employment-{item["organization_id"]}-'
            ):
                continue
            if attrs.get("employment_status") != "active_working_assignment":
                continue
            person = self.engine.state["entities"].get(f"agent-{employee_id}")
            if person is None or person.get("entity_type") != "person":
                continue
            if person.get("attributes", {}).get("runtime_status") != "verified":
                continue
            if item.get("assignee_id") == employee_id:
                continue

            employee_department = attrs.get("department") or "Unassigned"
            department_match = employee_department.casefold() == item["department"].casefold()
            profile = skill_profiles.get(
                f'{item["organization_id"]}:{employee_id}', {},
            )
            profile_skills = {
                skill["key"]: skill for skill in profile.get("skills", [])
            }
            required_skills = item.get("required_skills", [])
            matched_skills = []
            missing_skills = []
            unverified_skills = []
            insufficient_skills = []
            for required in required_skills:
                skill = profile_skills.get(required["key"])
                if skill is None:
                    missing_skills.append(required["name"])
                elif not skill["verified"]:
                    unverified_skills.append(required["name"])
                elif skill["level"] < required["min_level"]:
                    insufficient_skills.append({
                        "name": required["name"],
                        "required_level": required["min_level"],
                        "employee_level": skill["level"],
                    })
                else:
                    matched_skills.append(required["name"])
            skill_total = len(required_skills)
            skill_coverage = (
                len(matched_skills) / skill_total if skill_total else 1.0
            )
            skills_qualified = len(matched_skills) == skill_total
            assigned_items = [
                work for work in work_items
                if work.get("assignee_id") == employee_id
                and work["status"] in {
                    "ASSIGNED", "IN_PROGRESS", "SUBMITTED_FOR_REVIEW", "CHANGES_REQUESTED",
                }
            ]
            active_workload = len(assigned_items)
            overdue_workload = sum(
                1 for work in assigned_items
                if work.get("due_at")
                and parse_datetime(work["due_at"]) < self.engine.simulation_time
            )
            failed_attempts = sum(
                1 for work in work_items
                for entry in work.get("history", [])
                if entry.get("status") == "FAILED"
                and entry.get("actor_id") == employee_id
            )
            person_attrs = person.get("attributes", {})
            display_name = (
                person_attrs.get("display_name")
                or person_attrs.get("name")
                or employee_id
            )
            reasons = []
            if department_match:
                reasons.append("zgodność działu")
            else:
                reasons.append("inny dział")
            reasons.append(
                f"kompetencje: {len(matched_skills)}/{skill_total} wymaganych"
                if skill_total else "brak wymagań kompetencyjnych"
            )
            if missing_skills:
                reasons.append("brak: " + ", ".join(missing_skills))
            if unverified_skills:
                reasons.append("niezweryfikowane: " + ", ".join(unverified_skills))
            if insufficient_skills:
                reasons.append("za niski poziom: " + ", ".join(
                    f'{entry["name"]} ({entry["employee_level"]}/{entry["required_level"]})'
                    for entry in insufficient_skills
                ))
            reasons.append(f"aktywne zadania: {active_workload}")
            reasons.append(f"zaległe zadania: {overdue_workload}")
            candidates.append({
                "employee_id": employee_id,
                "display_name": display_name,
                "department": employee_department,
                "role": attrs.get("role", ""),
                "department_match": department_match,
                "required_skill_count": skill_total,
                "matched_skill_count": len(matched_skills),
                "skill_coverage": round(skill_coverage, 3),
                "skills_qualified": skills_qualified,
                "matched_skills": matched_skills,
                "missing_skills": missing_skills,
                "unverified_skills": unverified_skills,
                "insufficient_skills": insufficient_skills,
                "active_workload": active_workload,
                "overdue_workload": overdue_workload,
                "failed_attempts": failed_attempts,
                "reasons": reasons,
            })

        candidates.sort(
            key=lambda candidate: (
                not candidate["skills_qualified"],
                -candidate["skill_coverage"],
                not candidate["department_match"],
                candidate["active_workload"],
                candidate["overdue_workload"],
                candidate["failed_attempts"],
                candidate["employee_id"],
            )
        )
        for rank, candidate in enumerate(candidates, start=1):
            candidate["rank"] = rank
        return candidates

    def _get_work_item(self, work_item_id: str) -> dict[str, Any]:
        item = self._project_work_state()["work_items"].get(work_item_id)
        if item is None:
            raise SimulationError(f"Unknown work item: {work_item_id}")
        return item

    def _validate_government_source(self, item: dict[str, Any]) -> None:
        source = item.get("source_reference")
        if source is None:
            return
        if not isinstance(source, dict) or source.get("source_type") != "GOVERNMENT_DIRECTIVE":
            raise SimulationError("Work item contains an unsupported external source reference.")
        from .government_execution import (
            GovernmentExecutionError,
            GovernmentExecutionSimulator,
        )

        try:
            directive = GovernmentExecutionSimulator(self.engine)._require_executable_directive(
                source.get("source_id", "")
            )
        except GovernmentExecutionError as exc:
            raise SimulationError(str(exc)) from exc
        if (
            directive["approval_event_id"] != source.get("source_event_id")
            or directive["legal_basis_law_id"] != source.get("legal_basis_id")
        ):
            raise SimulationError(
                "Work item no longer matches its approved government directive and legal basis."
            )

    def list_work_items(
        self,
        organization_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        work_items = self._project_work_state()["work_items"].values()
        results = []
        for item in work_items:
            if organization_id and item["organization_id"] != organization_id:
                continue
            if status and item["status"] != status:
                continue
            results.append(deepcopy(item))
        return sorted(
            results,
            key=lambda item: (
                item.get("due_at") or "9999",
                item["created_at"],
                item["work_item_id"],
            ),
        )

    def create_work_item(
        self,
        organization_id: str,
        title: str,
        description: str,
        department: str,
        *,
        priority: str = "NORMAL",
        due_at: str | None = None,
        created_by: str = "SYSTEM",
        project_id: str | None = None,
        milestone_id: str | None = None,
        work_item_id: str | None = None,
        source_reference: dict[str, str] | None = None,
        owner_secret: str | None = None,
    ) -> dict[str, Any]:
        self._organization(organization_id)
        if not isinstance(title, str) or not 4 <= len(title.strip()) <= 120:
            raise SimulationError("Work-item title must contain 4–120 characters.")
        if not isinstance(description, str) or not 12 <= len(description.strip()) <= 4000:
            raise SimulationError("Work-item description must contain 12–4000 characters.")
        if not isinstance(department, str) or not department.strip():
            raise SimulationError("A department is required.")
        priority = str(priority).upper()
        if priority not in WORK_ITEM_PRIORITIES:
            raise SimulationError(f"Unsupported priority: {priority}")
        if not isinstance(created_by, str) or not created_by.strip():
            raise SimulationError("created_by must be a non-empty actor ID.")
        if work_item_id is not None and (
            not isinstance(work_item_id, str)
            or not 8 <= len(work_item_id) <= 128
            or not work_item_id[0].isalnum()
            or any(not (char.isalnum() or char in "-_.:") for char in work_item_id)
        ):
            raise SimulationError("work_item_id must contain 8–128 safe characters.")
        reference = None
        if source_reference is not None:
            if not isinstance(source_reference, dict) or set(source_reference) != {
                "source_type", "source_id", "source_event_id", "legal_basis_id"
            }:
                raise SimulationError("source_reference must contain the canonical source fields.")
            if source_reference.get("source_type") != "GOVERNMENT_DIRECTIVE":
                raise SimulationError("Unsupported external work-item source type.")
            if created_by.strip() != "OWNER":
                raise SimulationError("Government-linked work items must be created by OWNER.")
            if any(
                not isinstance(value, str) or not value.strip() or len(value) > 128
                for value in source_reference.values()
            ):
                raise SimulationError("External work-item source fields must be non-empty text of at most 128 characters.")
            from .economy import EconomyError, EconomySimulator

            try:
                EconomySimulator(self.engine, eager_load=False)._verify_owner_secret(
                    owner_secret or ""
                )
            except EconomyError as exc:
                raise SimulationError(str(exc)) from exc
            from .government_execution import (
                GovernmentExecutionError,
                GovernmentExecutionSimulator,
            )

            try:
                directive = GovernmentExecutionSimulator(
                    self.engine
                )._require_executable_directive(source_reference["source_id"])
            except GovernmentExecutionError as exc:
                raise SimulationError(str(exc)) from exc
            if (
                directive["approval_event_id"] != source_reference["source_event_id"]
                or directive["legal_basis_law_id"] != source_reference["legal_basis_id"]
            ):
                raise SimulationError(
                    "Work-item source reference does not match the currently approved ministry directive."
                )
            reference = dict(source_reference)

        due = None
        if due_at is not None:
            due_datetime = parse_datetime(due_at)
            if due_datetime < self.engine.simulation_time:
                raise SimulationError("Work-item due date cannot be in the past.")
            due = utc_iso(due_datetime)

        project = None
        if milestone_id and not project_id:
            raise SimulationError("A milestone link also requires a project_id.")
        if project_id:
            project = self._get_project(project_id)
            if project["organization_id"] != organization_id:
                raise SimulationError("A work item and its project must belong to the same organization.")
            if project["status"] not in {"PLANNING", "ACTIVE"}:
                raise SimulationError("Work items can be linked only to planning or active projects.")
        if milestone_id:
            milestone = self._project_work_state()["milestones"].get(milestone_id)
            if milestone is None or milestone["project_id"] != project_id:
                raise SimulationError("The selected milestone does not belong to this project.")
            if milestone["status"] in {"COMPLETED", "CANCELLED"}:
                raise SimulationError("Cannot create work for a completed or cancelled milestone.")

        existing_state = self._project_work_state()["work_items"]
        if work_item_id is not None and work_item_id in existing_state:
            existing = existing_state[work_item_id]
            if (
                existing.get("organization_id") == organization_id
                and existing.get("source_reference") == reference
                and existing.get("title") == title.strip()
                and existing.get("description") == description.strip()
                and existing.get("department") == department.strip()
                and existing.get("priority") == priority
                and existing.get("due_at") == due
                and existing.get("project_id") == project_id
                and existing.get("milestone_id") == milestone_id
                and existing.get("created_by") == created_by.strip()
            ):
                return deepcopy(existing)
            raise SimulationError(f"Work-item ID already exists: {work_item_id}")
        if reference is not None and any(
            item.get("source_reference") == reference
            for item in existing_state.values()
        ):
            raise SimulationError("This external source already has a linked work item.")

        now = utc_iso(self.engine.simulation_time)
        work_item_id = work_item_id or f"work-{uuid.uuid4().hex[:16]}"
        item = {
            "work_item_id": work_item_id,
            "organization_id": organization_id,
            "title": title.strip(),
            "description": description.strip(),
            "department": department.strip(),
            "priority": priority,
            "project_id": project_id,
            "milestone_id": milestone_id,
            "status": "OPEN",
            "assignee_id": None,
            "required_skills": [],
            "due_at": due,
            "created_by": created_by.strip(),
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "OPEN", "at": now, "actor_id": created_by.strip()}],
        }
        if reference is not None:
            item["source_reference"] = reference
        self.engine.record_domain_event("company.work_item_created", {"work_item": item})
        return deepcopy(self._get_work_item(work_item_id))

    def assign_work_item(
        self,
        work_item_id: str,
        assignee_id: str,
        *,
        actor_id: str = "SYSTEM",
        owner_secret: str | None = None,
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        self._validate_government_source(item)
        if item.get("source_reference", {}).get("source_type") == "GOVERNMENT_DIRECTIVE":
            from .economy import EconomyError, EconomySimulator

            try:
                EconomySimulator(self.engine, eager_load=False)._verify_owner_secret(
                    owner_secret or ""
                )
            except EconomyError as exc:
                raise SimulationError(str(exc)) from exc
        if item["status"] not in {"OPEN", "ASSIGNED", "FAILED", "CHANGES_REQUESTED"}:
            raise SimulationError("Only open, failed or revision-requested work items can be assigned.")
        if not isinstance(assignee_id, str) or not assignee_id.strip():
            raise SimulationError("A valid employee ID is required.")
        from .economy import EconomySimulator

        reward_contract = EconomySimulator(self.engine).get_development_reward_contract(work_item_id)
        if (
            reward_contract is not None
            and reward_contract["status"] != "CANCELLED"
            and assignee_id != reward_contract["agent_id"]
        ):
            raise SimulationError("A reward-contracted work item cannot be reassigned to another agent.")
        organization_id = item["organization_id"]
        employment = self.engine.state["entities"].get(
            f"employment-{organization_id}-{assignee_id}"
        )
        if employment is None:
            raise SimulationError(
                f"{assignee_id} is not registered as an employee of {organization_id}."
            )
        if employment["attributes"].get("employment_status") != "active_working_assignment":
            raise SimulationError(
                f"{assignee_id} cannot receive company work: employment is not active."
            )
        person = self.engine.state["entities"].get(f"agent-{assignee_id}")
        if person is None or person.get("entity_type") != "person":
            raise SimulationError(f"No Society identity exists for employee {assignee_id}.")
        self.engine.record_domain_event(
            "company.work_item_assigned",
            {"work_item_id": work_item_id, "assignee_id": assignee_id, "actor_id": actor_id},
        )
        return deepcopy(self._get_work_item(work_item_id))

    def start_work_item(
        self,
        work_item_id: str,
        *,
        actor_id: str | None = None,
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        self._validate_government_source(item)
        if item["status"] not in {"ASSIGNED", "CHANGES_REQUESTED"}:
            raise SimulationError("A work item must be assigned or returned for revision before it can start.")
        assignee_id = item["assignee_id"]
        if actor_id is not None and actor_id != assignee_id:
            raise SimulationError("Only the assigned agent may start this work item.")
        organization = self._organization(item["organization_id"])
        if str(organization["attributes"].get("agents_enabled", "")).lower() != "true":
            raise SimulationError("The organization has agents_enabled=false.")
        person = self.engine.state["entities"].get(f"agent-{assignee_id}")
        if person is None:
            raise SimulationError("Assigned Society identity no longer exists.")
        runtime_status = person["attributes"].get("runtime_status", "")
        if runtime_status != "verified":
            raise SimulationError(
                f"Agent {assignee_id} cannot start work: runtime_status={runtime_status or '(empty)'}, required verified."
            )
        milestone_id = item.get("milestone_id")
        if milestone_id:
            milestone = self._project_work_state()["milestones"].get(milestone_id)
            if milestone is None:
                raise SimulationError("Linked project milestone no longer exists.")
            if milestone["status"] in {"BLOCKED", "COMPLETED", "CANCELLED"}:
                raise SimulationError(
                    f"Cannot start work while milestone is {milestone['status']}."
                )
        self.engine.record_domain_event(
            "company.work_item_started",
            {"work_item_id": work_item_id, "assignee_id": assignee_id},
        )
        if milestone_id:
            milestone = self._project_work_state()["milestones"][milestone_id]
            if milestone["status"] == "OPEN":
                self.change_milestone_status(
                    milestone_id,
                    "IN_PROGRESS",
                    actor_id=assignee_id,
                    reason="A linked work item was started.",
                )
        return deepcopy(self._get_work_item(work_item_id))

    def submit_work_item(
        self,
        work_item_id: str,
        actor_id: str,
        result: str,
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        self._validate_government_source(item)
        if item["status"] != "IN_PROGRESS":
            raise SimulationError("Only an in-progress work item can be submitted.")
        if actor_id != item["assignee_id"]:
            raise SimulationError("Only the assigned agent may submit this work item.")
        if not isinstance(result, str) or not 12 <= len(result.strip()) <= 4000:
            raise SimulationError("Submission result must contain 12–4000 characters.")
        person = self.engine.state["entities"].get(f"agent-{actor_id}")
        if person is None or person["attributes"].get("runtime_status") != "verified":
            raise SimulationError("Agent identity must remain verified through submission.")
        self.engine.record_domain_event(
            "company.work_item_submitted",
            {"work_item_id": work_item_id, "actor_id": actor_id, "result": result.strip()},
        )
        return deepcopy(self._get_work_item(work_item_id))

    def complete_work_item(
        self,
        work_item_id: str,
        actor_id: str,
        result: str,
    ) -> dict[str, Any]:
        return self.submit_work_item(work_item_id, actor_id, result)

    def review_work_item(
        self,
        work_item_id: str,
        decision: str,
        feedback: str = "",
        *,
        reviewer_id: str = "OWNER",
        owner_secret: str | None = None,
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        self._validate_government_source(item)
        if item["status"] != "SUBMITTED_FOR_REVIEW":
            raise SimulationError("Only submitted work items can be reviewed.")
        if decision not in {"ACCEPTED", "CHANGES_REQUESTED"}:
            raise SimulationError("Review decision must be ACCEPTED or CHANGES_REQUESTED.")
        if decision == "CHANGES_REQUESTED" and not isinstance(feedback, str):
            raise SimulationError("Review feedback must be text.")
        if decision == "CHANGES_REQUESTED" and len(feedback.strip()) < 4:
            raise SimulationError("Provide a reason when requesting changes.")

        economy = None
        reward_contract = None
        if decision == "ACCEPTED":
            from .economy import EconomyError, EconomySimulator

            economy = EconomySimulator(self.engine)
            reward_contract = economy.get_development_reward_contract(work_item_id)
            if reward_contract is not None and reward_contract["status"] != "CANCELLED":
                if reviewer_id != "OWNER":
                    raise SimulationError("Only OWNER may accept a work item with a development reward contract.")
                try:
                    economy._verify_owner_secret(owner_secret or "")
                except EconomyError as exc:
                    raise SimulationError(str(exc)) from exc

        review_payload = {
            "work_item_id": work_item_id,
            "decision": decision,
            "feedback": feedback.strip(),
            "reviewer_id": reviewer_id,
        }
        if (
            decision == "ACCEPTED"
            and reward_contract is not None
            and reward_contract["status"] != "CANCELLED"
            and economy is not None
        ):
            review_payload["owner_signature"] = economy._sign_owner_payload(
                "company.work_item_reviewed",
                review_payload,
                owner_secret or "",
            )
        self.engine.record_domain_event(
            "company.work_item_reviewed",
            review_payload,
        )
        reviewed = self._get_work_item(work_item_id)
        milestone_id = reviewed.get("milestone_id")
        if decision == "ACCEPTED" and milestone_id:
            linked_items = [
                task for task in self._project_work_state()["work_items"].values()
                if task.get("milestone_id") == milestone_id
            ]
            if linked_items and all(
                task["status"] in {"ACCEPTED", "CANCELLED"} for task in linked_items
            ):
                milestone = self._project_work_state()["milestones"][milestone_id]
                if milestone["status"] in {"OPEN", "IN_PROGRESS", "BLOCKED"}:
                    self.change_milestone_status(
                        milestone_id,
                        "COMPLETED",
                        actor_id=reviewer_id,
                        reason="All linked work items were accepted or cancelled.",
                    )
        result = deepcopy(self._get_work_item(work_item_id))
        if reward_contract is not None and economy is not None:
            result["development_reward"] = economy.pay_development_reward(
                work_item_id,
                owner_secret or "",
            )
        return result

    def fail_work_item(
        self,
        work_item_id: str,
        actor_id: str,
        error: str,
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        if item["status"] != "IN_PROGRESS":
            raise SimulationError("Only an in-progress work item can be marked as failed.")
        if actor_id != item["assignee_id"]:
            raise SimulationError("Only the assigned agent may fail this work item.")
        self.engine.record_domain_event(
            "company.work_item_failed",
            {
                "work_item_id": work_item_id,
                "actor_id": actor_id,
                "error": str(error)[:2000],
            },
        )
        return deepcopy(self._get_work_item(work_item_id))

    def cancel_work_item(
        self,
        work_item_id: str,
        reason: str,
        *,
        actor_id: str = "SYSTEM",
    ) -> dict[str, Any]:
        item = self._get_work_item(work_item_id)
        if item["status"] in {"ACCEPTED", "CANCELLED"}:
            raise SimulationError("An accepted or cancelled work item cannot be cancelled.")
        if not isinstance(reason, str) or not 4 <= len(reason.strip()) <= 1000:
            raise SimulationError("Cancellation reason must contain 4–1000 characters.")
        from .economy import EconomySimulator

        reward_contract = EconomySimulator(self.engine).get_development_reward_contract(work_item_id)
        if reward_contract is not None and reward_contract["status"] != "CANCELLED":
            raise SimulationError(
                "Cancel the unpaid development reward contract with owner authorization before cancelling this work item."
            )
        self.engine.record_domain_event(
            "company.work_item_cancelled",
            {"work_item_id": work_item_id, "reason": reason.strip(), "actor_id": actor_id},
        )
        return deepcopy(self._get_work_item(work_item_id))

    CUSTOMER_ORDER_STATUSES = {"REQUESTED", "ACCEPTED", "DELIVERED", "CANCELLED"}

    def list_customer_orders(
        self,
        organization_id: str | None = None,
        *,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        state = self._project_work_state()["customer_orders"]
        results = []
        normalized_status = str(status).upper() if status else None
        for order in state.values():
            if organization_id and order["organization_id"] != organization_id:
                continue
            if normalized_status and order["status"] != normalized_status:
                continue
            results.append(deepcopy(order))
        return sorted(results, key=lambda item: (item["created_at"], item["order_id"]))

    def _get_customer_order(self, order_id: str) -> dict[str, Any]:
        order = self._project_work_state()["customer_orders"].get(order_id)
        if order is None:
            raise SimulationError(f"Unknown customer order: {order_id}")
        return order

    def create_customer_order(
        self,
        organization_id: str,
        product_id: str,
        quantity: int,
        buyer: str,
        *,
        requested_by: str = "OWNER",
        due_at: str | None = None,
        buyer_account_id: str | None = None,
    ) -> dict[str, Any]:
        self._organization(organization_id)
        product = self._get_product(product_id)
        if product["organization_id"] != organization_id:
            raise SimulationError("Customer order and product must belong to the same organization.")
        if product["product_type"] != "PHYSICAL_PRODUCT":
            raise SimulationError("Stock orders currently support physical products only.")
        if product["status"] != "AVAILABLE":
            raise SimulationError("Only available products can be ordered.")
        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1:
            raise SimulationError("Order quantity must be a positive integer.")
        if not isinstance(buyer, str) or not 2 <= len(buyer.strip()) <= 120:
            raise SimulationError("Buyer name must contain 2–120 characters.")
        if due_at is not None:
            try:
                due_at = utc_iso(parse_datetime(due_at))
            except (TypeError, ValueError) as exc:
                raise SimulationError("Order due date must be a valid ISO-8601 timestamp.") from exc
        now = utc_iso(self.engine.simulation_time)
        order_id = f"order-{uuid.uuid4().hex[:16]}"
        order = {
            "order_id": order_id,
            "organization_id": organization_id,
            "product_id": product_id,
            "product_name": product["name"],
            "quantity": quantity,
            "buyer": buyer.strip(),
            "requested_by": requested_by,
            "due_at": due_at,
            "status": "REQUESTED",
            "created_at": now,
            "updated_at": now,
            "history": [{"status": "REQUESTED", "at": now, "actor_id": requested_by}],
        }
        if buyer_account_id is not None:
            from .economy import EconomySimulator

            buyer_account_id = str(buyer_account_id).strip()
            economy = EconomySimulator(self.engine)
            price = economy.get_product_price(product_id)
            if price is None:
                raise SimulationError("This product has no SRT sale price.")
            report = economy.report()
            buyer_account = next(
                (account for account in report["accounts"] if account["account_id"] == buyer_account_id),
                None,
            )
            if buyer_account is None or (
                buyer_account["status"] != "ACTIVE"
                or buyer_account["account_type"] != "ASSET"
            ):
                raise SimulationError("Priced customer orders require an ACTIVE SRT buyer asset account.")
            total_price_minor = price["unit_price_minor"] * quantity
            if total_price_minor <= 0 or total_price_minor > 2**63 - 1:
                raise SimulationError("Priced customer order total is outside the supported SRT range.")
            seller_revenue_account_id = price.get("seller_revenue_account_id")
            if not seller_revenue_account_id:
                seller_revenue_account_id = economy.ensure_financial_account(
                    "ORGANIZATION", organization_id, "REVENUE",
                )["account_id"]
            buyer_expense_account_id = economy.ensure_financial_account(
                buyer_account["owner_type"],
                buyer_account["owner_id"],
                "EXPENSE",
            )["account_id"]
            order.update({
                "buyer_account_id": buyer_account_id,
                "buyer_owner_type": buyer_account["owner_type"],
                "buyer_owner_id": buyer_account["owner_id"],
                "seller_account_id": price["seller_account_id"],
                "buyer_expense_account_id": buyer_expense_account_id,
                "seller_revenue_account_id": seller_revenue_account_id,
                "unit_price_minor": price["unit_price_minor"],
                "total_price_minor": total_price_minor,
                "currency": "SRT",
            })
        self.engine.record_domain_event("company.customer_order_created", {"order": order})
        return deepcopy(self._get_customer_order(order_id))

    def accept_customer_order(
        self,
        order_id: str,
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        order = self._get_customer_order(order_id)
        if order["status"] != "REQUESTED":
            raise SimulationError("Only requested customer orders can be accepted.")
        product = self._get_product(order["product_id"])
        available = product.get("stock_quantity", 0) - product.get("stock_reserved", 0)
        if available < order["quantity"]:
            raise SimulationError(
                f"Insufficient finished stock: {available} available, {order['quantity']} requested."
            )
        from .logistics import LogisticsSimulator

        logistics = LogisticsSimulator(self.engine)
        warehouse_allocations = logistics.allocate_customer_order(order)
        self.engine.record_domain_event(
            "company.customer_order_accepted",
            {
                "order_id": order_id, "actor_id": actor_id,
                "warehouse_allocations": warehouse_allocations,
            },
        )
        return deepcopy(self._get_customer_order(order_id))

    def deliver_customer_order(
        self,
        order_id: str,
        *,
        actor_id: str = "OWNER",
        delivery_note: str = "",
        owner_secret: str | None = None,
    ) -> dict[str, Any]:
        order = self._get_customer_order(order_id)
        if order["status"] != "ACCEPTED":
            raise SimulationError("Only accepted customer orders can be delivered.")
        product = self._get_product(order["product_id"])
        if product.get("stock_reserved", 0) < order["quantity"] or product.get("stock_quantity", 0) < order["quantity"]:
            raise SimulationError("Reserved finished stock is inconsistent; delivery was blocked.")
        if order.get("buyer_account_id"):
            from .economy import EconomyError, EconomySimulator

            try:
                EconomySimulator(self.engine).settle_customer_order(
                    order_id,
                    owner_secret or "",
                    actor_id=actor_id,
                    delivery_note=delivery_note,
                )
            except EconomyError as exc:
                raise SimulationError(str(exc)) from exc
        else:
            self.engine.record_domain_event(
                "company.customer_order_delivered",
                {"order_id": order_id, "actor_id": actor_id, "delivery_note": delivery_note.strip()},
            )
        return deepcopy(self._get_customer_order(order_id))

    def cancel_customer_order(
        self,
        order_id: str,
        reason: str,
        *,
        actor_id: str = "OWNER",
    ) -> dict[str, Any]:
        order = self._get_customer_order(order_id)
        if order["status"] not in {"REQUESTED", "ACCEPTED"}:
            raise SimulationError("Only requested or accepted customer orders can be cancelled.")
        if not isinstance(reason, str) or not 4 <= len(reason.strip()) <= 1000:
            raise SimulationError("Cancellation reason must contain 4–1000 characters.")
        self.engine.record_domain_event(
            "company.customer_order_cancelled",
            {"order_id": order_id, "actor_id": actor_id, "reason": reason.strip()},
        )
        return deepcopy(self._get_customer_order(order_id))

    def _work_item_metrics(
        self,
        items: list[dict[str, Any]],
        *,
        all_items: list[dict[str, Any]] | None = None,
        actor_id: str | None = None,
    ) -> dict[str, Any]:
        now = self.engine.simulation_time
        accepted = [item for item in items if item["status"] == "ACCEPTED"]
        lead_times = []
        completed_on_time = 0
        completed_late = 0
        for item in accepted:
            accepted_at = item.get("accepted_at")
            if accepted_at:
                lead_times.append(
                    max(
                        0.0,
                        (parse_datetime(accepted_at) - parse_datetime(item["created_at"])).total_seconds() / 3600,
                    )
                )
                if item.get("due_at"):
                    if parse_datetime(accepted_at) <= parse_datetime(item["due_at"]):
                        completed_on_time += 1
                    else:
                        completed_late += 1
        overdue = sum(
            1 for item in items
            if item.get("due_at")
            and parse_datetime(item["due_at"]) < now
            and item["status"] not in {"ACCEPTED", "CANCELLED"}
        )
        history_items = all_items if all_items is not None else items
        failed_attempts = sum(
            1
            for item in history_items
            for entry in item.get("history", [])
            if entry.get("status") == "FAILED"
            and (actor_id is None or entry.get("actor_id") == actor_id)
        )
        rework_requests = sum(
            1 for item in items
            for entry in item.get("history", [])
            if entry.get("status") == "CHANGES_REQUESTED"
        )
        return {
            "tasks_assigned": len(items),
            "tasks_accepted": len(accepted),
            "tasks_in_progress": sum(item["status"] == "IN_PROGRESS" for item in items),
            "tasks_pending_review": sum(item["status"] == "SUBMITTED_FOR_REVIEW" for item in items),
            "tasks_failed": sum(item["status"] == "FAILED" for item in items),
            "tasks_cancelled": sum(item["status"] == "CANCELLED" for item in items),
            "tasks_overdue": overdue,
            "failed_attempts": failed_attempts,
            "rework_requests": rework_requests,
            "completed_on_time": completed_on_time,
            "completed_late": completed_late,
            "average_cycle_hours": round(sum(lead_times) / len(lead_times), 2) if lead_times else None,
        }

    def report(self) -> dict[str, Any]:
        organizations = [
            entity for entity in self.engine.state["entities"].values()
            if entity.get("entity_type") == "organization"
        ]
        company_state = self._project_work_state()
        work_items = company_state["work_items"]
        projects = company_state["projects"]
        milestones = company_state["milestones"]
        production_orders = company_state["production_orders"]
        customer_orders = company_state["customer_orders"]
        results = []
        for organization in sorted(organizations, key=lambda item: item["entity_id"]):
            org_id = organization["attributes"].get("organization_id", "")
            if not org_id:
                continue
            employees = [
                entity for entity in self.engine.state["entities"].values()
                if entity.get("entity_type") == "employment"
                and entity["attributes"].get("employee_id")
                and entity["entity_id"].startswith(f"employment-{org_id}-")
            ]
            positions = [
                entity for entity in self.engine.state["entities"].values()
                if entity.get("entity_type") == "position"
                and entity["entity_id"].startswith(f"position-{org_id}-")
            ]
            by_employment = Counter(
                entity["attributes"].get("employment_status", "(empty)")
                for entity in employees
            )
            department_counts: dict[str, dict[str, int]] = defaultdict(
                lambda: {"employees": 0, "active": 0, "positions": 0, "vacancies": 0}
            )
            active_employees = 0
            runtime_ready = 0
            for employee in employees:
                attrs = employee["attributes"]
                department = attrs.get("department") or "Unassigned"
                department_counts[department]["employees"] += 1
                if attrs.get("employment_status") == "active_working_assignment":
                    active_employees += 1
                    department_counts[department]["active"] += 1
                    agent = self.engine.state["entities"].get(
                        f"agent-{attrs.get('employee_id', '')}"
                    )
                    if agent and agent["attributes"].get("runtime_status") == "verified":
                        runtime_ready += 1
            vacant_positions = 0
            for position in positions:
                attrs = position["attributes"]
                department = attrs.get("department") or "Unassigned"
                department_counts[department]["positions"] += 1
                occupancy = (attrs.get("occupancy_status") or "").lower()
                try:
                    quantity = max(1, int(attrs.get("quantity") or 1))
                except (TypeError, ValueError):
                    quantity = 1
                occupied = occupancy.startswith(("filled", "occupied", "obsadzone"))
                vacancies = 0 if occupied else quantity
                vacant_positions += vacancies
                department_counts[department]["vacancies"] += vacancies

            org_work = [item for item in work_items.values() if item["organization_id"] == org_id]
            org_projects = [
                project for project in projects.values()
                if project["organization_id"] == org_id
            ]
            org_products = [
                product for product in company_state["products"].values()
                if product["organization_id"] == org_id
            ]
            product_counts = Counter(product["status"] for product in org_products)
            org_customer_orders = [
                order for order in customer_orders.values()
                if order["organization_id"] == org_id
            ]
            customer_order_counts = Counter(order["status"] for order in org_customer_orders)
            org_production_orders = [
                order for order in production_orders.values()
                if order["organization_id"] == org_id
            ]
            production_counts = Counter(
                order["status"] for order in org_production_orders
            )
            org_resources = [
                resource for resource in company_state["resources"].values()
                if resource["organization_id"] == org_id
            ]
            org_reservations = [
                reservation for reservation in company_state["reservations"].values()
                if reservation["organization_id"] == org_id
                and reservation["remaining"] > 0
            ]
            org_milestones = [
                milestone for milestone in milestones.values()
                if milestone["organization_id"] == org_id
            ]
            project_counts = Counter(project["status"] for project in org_projects)
            task_counts = Counter(item["status"] for item in org_work)
            overdue = sum(
                1 for item in org_work
                if item.get("due_at")
                and parse_datetime(item["due_at"]) < self.engine.simulation_time
                and item["status"] not in {"COMPLETED", "CANCELLED"}
            )
            alerts = []
            for item in org_work:
                if (
                    item.get("due_at")
                    and parse_datetime(item["due_at"]) < self.engine.simulation_time
                    and item["status"] not in {"ACCEPTED", "CANCELLED"}
                ):
                    alerts.append({
                        "organization_id": org_id,
                        "type": "TASK_OVERDUE",
                        "severity": "HIGH",
                        "reference_id": item["work_item_id"],
                        "message": f"Task is overdue: {item['title']}",
                    })
                if item["status"] == "SUBMITTED_FOR_REVIEW":
                    alerts.append({
                        "organization_id": org_id,
                        "type": "TASK_PENDING_REVIEW",
                        "severity": "INFO",
                        "reference_id": item["work_item_id"],
                        "message": f"Task awaits owner review: {item['title']}",
                    })
                if (
                    item["status"] == "OPEN"
                    and item["priority"] in {"HIGH", "URGENT"}
                    and not item.get("assignee_id")
                ):
                    alerts.append({
                        "organization_id": org_id,
                        "type": "HIGH_PRIORITY_UNASSIGNED",
                        "severity": "MEDIUM",
                        "reference_id": item["work_item_id"],
                        "message": f"High-priority task is not assigned: {item['title']}",
                    })
            for milestone in org_milestones:
                if (
                    milestone.get("due_at")
                    and parse_datetime(milestone["due_at"]) < self.engine.simulation_time
                    and milestone["status"] not in {"COMPLETED", "CANCELLED"}
                ):
                    alerts.append({
                        "organization_id": org_id,
                        "type": "MILESTONE_OVERDUE",
                        "severity": "HIGH",
                        "reference_id": milestone["milestone_id"],
                        "message": f"Milestone is overdue: {milestone['title']}",
                    })
            for project in org_projects:
                if project["status"] == "BLOCKED":
                    alerts.append({
                        "organization_id": org_id,
                        "type": "PROJECT_BLOCKED",
                        "severity": "MEDIUM",
                        "reference_id": project["project_id"],
                        "message": f"Project is blocked: {project['title']}",
                    })
            for resource in org_resources:
                available = resource["quantity"] - resource["reserved"]
                if available <= resource["reorder_level"]:
                    alerts.append({
                        "organization_id": org_id,
                        "type": "RESOURCE_REORDER",
                        "severity": "MEDIUM",
                        "reference_id": resource["resource_id"],
                        "message": (
                            f"Resource at or below reorder level: {resource['name']} "
                            f"({available} {resource['unit']} available)"
                        ),
                    })
            products_below_reorder = 0
            for product in org_products:
                reorder_point = product.get("reorder_point")
                if reorder_point is None:
                    continue
                available = max(
                    0, product.get("stock_quantity", 0) - product.get("stock_reserved", 0)
                )
                if available <= reorder_point:
                    products_below_reorder += 1
                    alerts.append({
                        "organization_id": org_id,
                        "type": "FINISHED_STOCK_REORDER",
                        "severity": "MEDIUM",
                        "reference_id": product["product_id"],
                        "message": (
                            f"Finished product at or below reorder point: {product['name']} "
                            f"({available} available; reorder point {reorder_point})"
                        ),
                    })
            employee_performance = []
            for employee in employees:
                employee_id = employee["attributes"].get("employee_id")
                if not employee_id:
                    continue
                assigned_items = [
                    item for item in org_work
                    if item.get("assignee_id") == employee_id
                ]
                metrics = self._work_item_metrics(
                    assigned_items, all_items=org_work, actor_id=employee_id,
                )
                if metrics["tasks_assigned"] or metrics["failed_attempts"]:
                    person = self.engine.state["entities"].get(f"agent-{employee_id}", {})
                    person_attrs = person.get("attributes", {})
                    employee_performance.append({
                        "employee_id": employee_id,
                        "display_name": (
                            person_attrs.get("display_name")
                            or person_attrs.get("name")
                            or employee_id
                        ),
                        "department": employee["attributes"].get("department") or "Unassigned",
                        "employment_status": employee["attributes"].get("employment_status", ""),
                        **metrics,
                    })
            department_performance = []
            department_names = sorted({item.get("department") or "Unassigned" for item in org_work})
            for department in department_names:
                department_items = [
                    item for item in org_work
                    if (item.get("department") or "Unassigned") == department
                ]
                department_performance.append({
                    "department": department,
                    **self._work_item_metrics(department_items),
                })
            alerts.sort(
                key=lambda item: (
                    {"HIGH": 0, "MEDIUM": 1, "INFO": 2}.get(item["severity"], 3),
                    item["type"],
                    item["reference_id"],
                )
            )
            attrs = organization["attributes"]
            results.append({
                "organization_id": org_id,
                "name": attrs.get("name", org_id),
                "type": attrs.get("type", ""),
                "organization_status": attrs.get("status", organization["status"]),
                "agents_enabled": str(attrs.get("agents_enabled", "")).lower() == "true",
                "financial_operations_enabled": str(attrs.get("financial_operations_enabled", "")).lower() == "true",
                "employees_total": len(employees),
                "employees_active": active_employees,
                "employees_runtime_ready": runtime_ready,
                "employment_statuses": dict(sorted(by_employment.items())),
                "positions_total": len(positions),
                "positions_vacant": vacant_positions,
                "departments": {key: dict(value) for key, value in sorted(department_counts.items())},
                "projects_total": len(org_projects),
                "projects_by_status": dict(sorted(project_counts.items())),
                "products_total": len(org_products),
                "products_by_status": dict(sorted(product_counts.items())),
                "products_below_reorder_point": products_below_reorder,
                "customer_orders_total": len(org_customer_orders),
                "customer_orders_by_status": dict(sorted(customer_order_counts.items())),
                "finished_stock_units": sum(item.get("stock_quantity", 0) for item in org_products),
                "finished_stock_reserved": sum(item.get("stock_reserved", 0) for item in org_products),
                "finished_stock_available": sum(item.get("stock_quantity", 0) - item.get("stock_reserved", 0) for item in org_products),
                "production_orders_total": len(org_production_orders),
                "production_orders_by_status": dict(sorted(production_counts.items())),
                "production_units_ordered": sum(order["quantity"] for order in org_production_orders),
                "production_units_completed": sum(
                    order["quantity"] for order in org_production_orders
                    if order["status"] == "COMPLETED"
                ),
                "resources_total": len(org_resources),
                "resource_quantity_total": sum(item["quantity"] for item in org_resources),
                "resource_quantity_reserved": sum(item["reserved"] for item in org_resources),
                "resource_quantity_available": sum(
                    item["quantity"] - item["reserved"] for item in org_resources
                ),
                "resources_below_reorder_level": sum(
                    item["quantity"] - item["reserved"] <= item["reorder_level"]
                    for item in org_resources
                ),
                "active_reservations": len(org_reservations),
                "milestones_total": len(org_milestones),
                "milestones_completed": sum(
                    milestone["status"] == "COMPLETED" for milestone in org_milestones
                ),
                "work_items_total": len(org_work),
                "work_items_by_status": dict(sorted(task_counts.items())),
                "work_items_overdue": overdue,
                "employee_performance": sorted(
                    employee_performance, key=lambda item: (item["department"], item["employee_id"]),
                ),
                "department_performance": department_performance,
                "alerts": alerts,
            })
        all_alerts = [
            alert for organization in results
            for alert in organization["alerts"]
        ]
        return {
            "world_id": self.engine.world_id,
            "mode": "SANDBOX",
            "simulation_time": utc_iso(self.engine.simulation_time),
            "organizations": results,
            "alerts": all_alerts,
            "totals": {
                "organizations": len(results),
                "employees": sum(item["employees_total"] for item in results),
                "active_employees": sum(item["employees_active"] for item in results),
                "runtime_ready_employees": sum(item["employees_runtime_ready"] for item in results),
                "positions": sum(item["positions_total"] for item in results),
                "vacancies": sum(item["positions_vacant"] for item in results),
                "projects": sum(item["projects_total"] for item in results),
                "products": sum(item["products_total"] for item in results),
                "products_below_reorder_point": sum(item["products_below_reorder_point"] for item in results),
                "customer_orders": sum(item["customer_orders_total"] for item in results),
                "finished_stock_available": sum(item["finished_stock_available"] for item in results),
                "production_orders": sum(item["production_orders_total"] for item in results),
                "production_units_ordered": sum(item["production_units_ordered"] for item in results),
                "production_units_completed": sum(item["production_units_completed"] for item in results),
                "resources": sum(item["resources_total"] for item in results),
                "resource_quantity_available": sum(item["resource_quantity_available"] for item in results),
                "active_reservations": sum(item["active_reservations"] for item in results),
                "milestones": sum(item["milestones_total"] for item in results),
                "milestones_completed": sum(item["milestones_completed"] for item in results),
                "work_items": sum(item["work_items_total"] for item in results),
                "alerts": len(all_alerts),
            },
            "financial_operations_performed": False,
        }

    def run_days(self, days: int = 1) -> dict[str, Any]:
        if not isinstance(days, int) or not 1 <= days <= 365:
            raise SimulationError("Sandbox company cycle must advance between 1 and 365 days.")
        results = []
        for _ in range(days):
            self.engine.advance_time(days=1)
            daily_report = self.report()
            day = self.engine.simulation_time.date().isoformat()
            already_recorded = any(
                event["event_type"] == "company.daily_cycle_recorded"
                and event["payload"].get("date") == day
                for event in self.engine.state["domain_events"]
            )
            if already_recorded:
                raise SimulationError(f"Company daily cycle already recorded for {day}.")
            payload = {
                "date": day,
                "simulation_time": daily_report["simulation_time"],
                "summary": daily_report["totals"],
                "organization_count": len(daily_report["organizations"]),
                "alerts": daily_report["alerts"],
            }
            self.engine.record_domain_event("company.daily_cycle_recorded", payload)
            results.append(payload)
        return {"days_run": len(results), "daily_cycles": results, "report": self.report()}
