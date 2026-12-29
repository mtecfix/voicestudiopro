# Local Session Manifest

The browser prototype can export a JSON manifest from the session review screen. This is a metadata-only handoff artifact; it does not contain audio bytes, transcript text, microphone identifiers, names, email addresses, provider credentials or AWS resource identifiers.

## Schema

- `schemaVersion`: manifest schema version.
- `product`: product identifier.
- `sessionStartedAt`: ISO 8601 timestamp captured when the browser session begins.
- `exportedAt`: ISO 8601 export timestamp.
- `authorization.speakerType`: `own_voice` or `explicitly_authorized_speaker`.
- `authorization.confirmed`: whether the user checked the authorization acknowledgement.
- `storage`: currently `browser_local_only`.
- `uploadConfigured`: currently `false`.
- `segments`: ordered prompt metadata with segment number, title and captured boolean.

## Important limitations

The manifest is not proof of identity, legal consent, ownership, or provider authorization. A checkbox cannot replace a signed or otherwise auditable consent record. Before production provisioning, the backend must bind a versioned consent record to the authenticated subject, permitted purpose, provider scope, and relevant voice profile lifecycle.

The exported manifest does not contain audio. Audio remains in browser memory and is lost when the page is closed or refreshed. Secure upload, server-side validation, quality analysis and deletion workflows are not implemented in this prototype.
