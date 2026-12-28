# Voice Profile Lifecycle

## Definition
A VoiceProfile is an application record referencing a provider-managed voice asset; it is not necessarily the model binary.

## States
DRAFT -> DATASET_READY -> SUBMISSION_PENDING -> PROVISIONING -> ACTIVE -> DISABLED -> DELETION_PENDING -> DELETED. FAILED and REJECTED are also possible.

## Fields
Internal opaque ID; owner/tenant ID; user display label; provider name and provider reference; consent reference/scope; source session; timestamps; capabilities; retention/deletion state; audit metadata.

## Access
Users may list and use only profiles they own or are explicitly granted. Verify tenant ownership on every operation. Sharing is disabled by default. Team sharing, if added, must be explicit, revocable and audited. Verify compatibility before video job submission.

## Disable and delete
Disabling immediately blocks new jobs. Deletion should block new use, cancel/flag pending work, remove source and derived media, call provider deletion where available, record provider confirmation, and retain only minimum required audit evidence. Provider backups/retention windows may remain outside application control; communicate limitations and do not claim completion before confirmation.
