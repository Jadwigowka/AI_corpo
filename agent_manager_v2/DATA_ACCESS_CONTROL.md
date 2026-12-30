# Data access control and agent data separation

The `data_access.py` module provides a fail-closed ACL foundation for data
classified as `PUBLIC`, `ORGANIZATION`, `CONFIDENTIAL`, `PRIVATE` or `SECRET`.

- PUBLIC resources may be read by any identified agent.
- ORGANIZATION resources require an explicit local `organization_member` grant
  for the resource's organization and requested action.
- CONFIDENTIAL resources require an explicit role such as `hr_reader` or
  `hr_writer`, scoped to the same organization.
- PRIVATE resources are accessible only to their declared owner.
- SECRET resources are not served by this local data store.

Grants are loaded from the ignored local file
`agent_manager_data/data_access_permissions.json`. Missing configuration means
no grants; malformed configuration fails closed. Example:

```json
{
  "version": 1,
  "grants": [
    {
      "organization_id": "CORP-A",
      "role": "organization_member",
      "action": "read",
      "actor_ids": ["AGENT-001", "AGENT-002"]
    },
    {
      "organization_id": "CORP-A",
      "role": "hr_reader",
      "action": "read",
      "actor_ids": ["AGENT-HR"]
    }
  ]
}
```

This ACL is a policy primitive, not a claim that every existing GUI or local
administrator operation is already routed through it. The local process owner
can still inspect local files. The current communication subsystem is not
end-to-end encrypted. Do not put credentials, private keys or SECRET material
in the repository. Production activation remains disabled pending integration
at every data-access boundary and independent security review.
