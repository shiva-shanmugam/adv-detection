// Only these synthetic fixtures are bundled. No directory scan or user-supplied paths.
import exchangeBrief from "../../examples/exchange-inbox-rules/advisory.txt?raw"
import exchangeTrain from "../../examples/exchange-inbox-rules/training.jsonl?raw"
import exchangeHeld from "../../examples/exchange-inbox-rules/held-out.jsonl?raw"
import awsBrief from "../../examples/aws-permission-changes/advisory.txt?raw"
import awsTrain from "../../examples/aws-permission-changes/training.jsonl?raw"
import awsHeld from "../../examples/aws-permission-changes/held-out.jsonl?raw"
import windowsBrief from "../../examples/windows-account-creation/advisory.txt?raw"
import windowsTrain from "../../examples/windows-account-creation/training.jsonl?raw"
import windowsHeld from "../../examples/windows-account-creation/held-out.jsonl?raw"
import linuxBrief from "../../examples/linux-privileged-groups/advisory.txt?raw"
import linuxTrain from "../../examples/linux-privileged-groups/training.jsonl?raw"
import linuxHeld from "../../examples/linux-privileged-groups/held-out.jsonl?raw"
import sharingBrief from "../../examples/m365-file-sharing/advisory.txt?raw"
import sharingTrain from "../../examples/m365-file-sharing/training.jsonl?raw"
import sharingHeld from "../../examples/m365-file-sharing/held-out.jsonl?raw"

export const examples = [
  {
    platform: "microsoft 365 / exchange",
    title: "suspicious email forwarding",
    description: "an overdue invoice reveals a rule that copies mail outside finance.",
    review:
      "check the recipient and whether the change succeeded. held-out line 11 forwards evidence to an external auditor under approval FIN-2841. the ticket is outside the mail log.",
    advisory: exchangeBrief,
    training: exchangeTrain,
    held_out: exchangeHeld,
  },
  {
    platform: "aws cloudtrail",
    title: "unexpected permission changes",
    description: "who changed a reporting role during a release freeze?",
    review:
      "compare direct production grants with deployment jobs, removals and denied requests. held-out line 9 restored the rates importer under emergency change OPS-917.",
    advisory: awsBrief,
    training: awsTrain,
    held_out: awsHeld,
  },
  {
    platform: "windows / security log",
    title: "unusual account creation",
    description: "one checkout kiosk has an extra user. check the other branches.",
    review:
      "look for account creation on kiosks by a person. held-out line 20 is a documented repair account from a store outage. the service ticket explains the exception.",
    advisory: windowsBrief,
    training: windowsTrain,
    held_out: windowsHeld,
  },
  {
    platform: "linux / audit",
    title: "privileged account changes",
    description: "which imaging servers gained administrators outside scheduled jobs?",
    review:
      "check successful additions to both privileged groups on production hosts. the on-call team approved temporary cover for the account on held-out line 11.",
    advisory: linuxBrief,
    training: linuxTrain,
    held_out: linuxHeld,
  },
  {
    platform: "microsoft 365 / sharepoint + onedrive",
    title: "unusual file sharing",
    description: "a client found a public link to a private estimate. what else is exposed?",
    review:
      "check new public links to sensitive files. the register on held-out line 19 contained private visitor details, but the catalogue still marked it unclassified.",
    advisory: sharingBrief,
    training: sharingTrain,
    held_out: sharingHeld,
  },
]

export type Example = (typeof examples)[number]
