# Szablon wiadomości

Poniższy szablon opisuje przyszły rekord. To przykład struktury, nie aktywna skrzynka.

```json
{
  "message_id": "MSG-000001",
  "thread_id": "THREAD-000001",
  "from": {
    "organization_id": "CORP-001",
    "employee_id": "EMP-0001"
  },
  "to": [
    {
      "organization_id": "CORP-002",
      "employee_id": "EMP-0002"
    }
  ],
  "type": "OFFICIAL",
  "subject": "Temat wiadomości",
  "body": "Treść wiadomości.",
  "created_at": "2026-12-28T12:00:00+01:00",
  "status": "DRAFT",
  "reply_to": null,
  "classification": "PUBLIC"
}
```

Ważne: przykładowe identyfikatory nie odpowiadają rzeczywistym pracownikom. Nie tworzyć na ich podstawie kont ani pamięci.