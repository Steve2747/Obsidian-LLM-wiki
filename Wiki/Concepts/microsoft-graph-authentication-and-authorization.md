---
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
verified:
  - by: "human:human"
    at: "2026-12-18T00:45:06Z"
    decision: "decision_94a168a1ca39d6f7e7907031"
---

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
