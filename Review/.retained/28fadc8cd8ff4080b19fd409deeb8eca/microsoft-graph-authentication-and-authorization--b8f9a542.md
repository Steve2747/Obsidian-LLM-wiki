---
# llm-wiki:review-properties:start
review_action: "none"
review_feedback: null
review_rationale: null
decision_scope: "current"
memory_preference: "default"
contradiction_resolution: null
projection_version: "1.2.0"
projection_sha256: "bd19a7fad621c79db466919786bd7375ea44ef46e69229e90edc451176105191"
case_id: "case_0debb8960391b8f9a542"
case_revision: 1
case_etag: "590ac60e896f7963bea35be277825095e947498c1d626b45b0a22f8ed8d6e0d8"
review_domain: "wiki"
case_type: "proposal"
review_status: "awaiting_review"
priority: "normal"
target: "Wiki/Concepts/microsoft-graph-authentication-and-authorization.md"
candidate_origin: "ai"
proposed_note_type: "concept"
proposed_operation: "create"
review_lane: "standard"
reason_codes:
  - "REVIEW_REQUIRED"
  - "SOURCE_NEW"
  - "UNCERTAINTY_REVIEW_REQUIRED"
proposal_id: "proposal_24eb8f3f17e176171c48ac46"
proposal_sha256: "d41ef0fa8e3e524481b735f47b4e0347d2fdf24abeecb2878a3f679795f9fc39"
# llm-wiki:review-properties:end
type: Concept
knowledge_shape: "mechanism"
tags:
  - "concept"
topics:
  []
status: seed
created: "2026-12-17"
updated: "2026-12-17"
sources:
  - "[[Raw/Articles/Authentication and authorization basics]]"
source_count: 1
aliases:
  []
origin: ai
author: "ai:unknown"
generated:
  by: "unknown"
  at: "2026-12-17T23:27:46Z"
verified: []
---

<!-- llm-wiki:review-ui:start -->
> [!warning] Review before adding to the Wiki
> **Why paused: The librarian is uncertain**
> The source is an overview; it does not cover token lifetimes, refresh flows, every identity platform scenario, or tenant-specific consent behavior.
>
> **Does this source-grounded concept belong in your Wiki?**
> **The librarian found a distinct, reusable concept**
> The source explains the core requirements for an app to access Microsoft Graph; a Concept page gives identity/access work a durable mechanism overview rather than a source-specific walkthrough.
> **Uncertainty:** The source is an overview; it does not cover token lifetimes, refresh flows, every identity platform scenario, or tenant-specific consent behavior.
> Edit this proposed page directly if needed. Then use the review controls in Properties.
> Approval applies the exact page you reviewed after hashes and schema are checked again.

<details><summary>Advanced review details</summary>

- Case: `case_0debb8960391b8f9a542`
- Revision: `1`
- Reason: `REVIEW_REQUIRED, SOURCE_NEW, UNCERTAINTY_REVIEW_REQUIRED`
- Target: `Wiki/Concepts/microsoft-graph-authentication-and-authorization.md`

</details>
<!-- llm-wiki:review-ui:end -->
# Microsoft Graph authentication and authorization

How an app registers with the Microsoft identity platform, chooses delegated or app-only access, requests and consents to permissions, and presents a Bearer access token to Microsoft Graph.

## Definition

Microsoft Graph is a protected API gateway for accessing data in Microsoft cloud services such as Microsoft Entra ID and Microsoft 365. The Microsoft identity platform authorizes and verifies that an app is allowed to call it. Before an app can be authorized, the identity platform must know about it: registration establishes an Application ID, one or more Redirect URIs, and a Credential (a client secret, certificate, or federated identity credential). Credentials are required for confidential client applications but not for public clients such as native, mobile, and single-page apps.

## Mechanism

There are two access scenarios. Delegated access means the app acts on behalf of a signed-in user; both the client app and the user must be authorized. It combines delegated permissions (scopes) with the user's permissions to the resource, which may come from ownership, sharing, or role-based access control. App-only access means the app acts with its own identity, without a signed-in user; it is suitable for automation and background services. It uses application permissions (app roles) or ownership of the resource it manages.

An app must have permissions regardless of scenario. Delegated permissions let the app act on behalf of the user; application permissions let the app access data on its own. Permissions may be preauthorized by an administrator, consented by the user, or require administrator consent for higher-impact permissions. Access tokens contain claims about the app and, in delegated scenarios, the user; web APIs use those claims to validate the caller and authorization. The app sends the token as a Bearer token in the Authorization header. MSAL client libraries and Microsoft server middleware abstract validation, caching, and connection handling; direct endpoints are possible but libraries are recommended.

## Why it matters

Correct registration, access-scenario choice, permissions, and consent prevent unauthorized access and failed requests. App-only identity is powerful and must be scoped and protected. Delegated access depends on the signed-in user's permissions. Access-token claims and the Bearer header are the enforcement mechanism for calling a protected resource.

## Limitations

This is an overview of requirements, not a complete protocol guide. It does not cover token lifetimes, refresh flows, every identity platform scenario, or tenant-specific consent behavior. Application permissions are broad and should be granted only when the app's automation or background role justifies them; delegated access is limited by the user's existing permissions.

## Related

- [[Wiki/index]]

## Sources

- [[Raw/Articles/Authentication and authorization basics]]
