# Who changed the invoice routing?

A supplier calls Accounts Payable about conflicting bank details. The mailbox owner finds an unfamiliar rule that copies invoices outside the company. Which other changes deserve a call to the mailbox owner?

This is a synthetic incident at a fictional company. The people, approvals, addresses and audit records are invented. All recipient domains use the reserved `.example` suffix. The records show configuration changes. They cannot establish whether anyone received a message or money changed hands.

## Run the exercise

On **New run**, choose the three files below and select **Start run**. Leave the limit at five attempts. The local model sees the advisory, training field names and feedback on training failures. The app evaluates the selected rule once on November's records.

| Upload field | File | Contents |
| --- | --- | --- |
| Advisory | [advisory.txt](advisory.txt) | October incident report |
| Training logs | [training.jsonl](training.jsonl) | 64 October records, including 4 confirmed unauthorized changes |
| Held-out logs | [held-out.jsonl](held-out.jsonl) | 32 November records from a separate group of users and mailboxes |

## Review the alerts

In **Run detail**, choose **held-out** and select individual symbols to inspect the records. Compare the destination with the change outcome. A failed request to an outside recipient and a successful handoff to a contracted processor are both routine in this exercise.

<details>
<summary>Analyst notes and answer key</summary>

The following case notes are outside the model inputs. Line numbers refer to the original held-out file. Use the first eight characters of the event ID to find the same record in a filtered view.

| Line | ID prefix | Rule | Investigator finding |
| --- | --- | --- | --- |
| 1 | `3d281f21` | Invoice copies | The East team sends invoices to its contracted processor. The name also appears in the October incident. |
| 5 | `b69695a9` | Statements | An edit redirected statements to an address the East team did not authorize. |
| 9 | `74ce7b78` | Invoice copies | The change failed. It did not establish a forwarding rule. |
| 11 | `0a7574e1` | Quarterly evidence | Finance approved a temporary arrangement with Rowan Audit under change ticket FIN-2841. The auditor is outside the standing partner list. |
| 17 | `b1ab3877` | Remittance advice | Receivables confirmed that the external forwarding destination was unauthorized. |
| 24 | `34af6771` | Expense claims | The expense team denied requesting this edit to an existing rule. |

The three confirmed unauthorized changes are lines 5, 17 and 24. If line 11 also alerts, count it as a false positive. The separate approval ticket explains why a valid alert condition can still require human review.

The [rule from the verified local run](reference.yml) matched all three unauthorized changes and the approved audit exception. Its recipient classification depends on this exercise’s domain lookup. A different model may produce a different rule.

</details>

## How the records are represented

Microsoft documents [mailbox rule audit operations](https://learn.microsoft.com/en-us/purview/audit-log-identify-mailbox-rules) and the [Office 365 audit schema](https://learn.microsoft.com/en-us/office/office-365-management-api/office-365-management-activity-api-schema). This exercise uses a flat subset for the app. Raw audit exports require normalization before use.

- The outer `id` identifies the audit event. The outer `label` records the analyst verdict. Neither is a rule input.
- `Operation` is the type of change. `ResultStatus` is the string `True` or `False` for the change itself. Timestamps are UTC.
- `RuleName`, `RuleAction`, `Recipient`, `Folder` and `SubjectContainsWords` represent selected rule parameters flattened into fields. Missing parameters are omitted.
- `DestinationScope` is a local enrichment based only on the recipient domain. `mariner.example` is internal. `ledgerworks.example` and `caseflow.example` are partners. Other recipient domains are external. The domain lookup has no access to case decisions or individual approvals.
