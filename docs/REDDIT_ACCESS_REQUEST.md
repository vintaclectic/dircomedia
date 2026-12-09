# Reddit commercial API access request

Prepared for the Dirco Media owner on November 26, 2026. The original DirHaven Reddit draft is pending in Dirco Media under ID `3422e0d4-e48e-4f07-908c-86da9af9cd42`.

## Application copy

**Subject** — Commercial access request for Dirco Media, an owner-operated publishing desk for DirHaven

I operate Dirco Media (dircomedia.com) and DirHaven (app.dirhaven.com), a directory discovery and media application with free and paid plans. I request written permission for a narrowly scoped commercial integration. An operator would select one destination, review its current rules, disclose our affiliation, and approve an individual submission. Our expected volume is at most one DirHaven submission per week. We will follow a lower limit or narrower scope if required.

We request identity and submit access for the authorized operator. If separately approved, we would use read access only for threads we authored, to review genuine feedback on product usability, privacy and documentation. We propose retaining aggregate counts, the public thread reference, and editorial decisions. Please advise on permitted retention and removal procedures. This request excludes private messages, voting, audience profiling, ad targeting, automated promotional replies and AI training on Reddit data.

Our external desk also manages X and records owner approvals before release. We are open to a Devvit integration where that better fits Reddit's requirements. Please identify the suitable approval, app labeling, commercial contract and OAuth configuration for this use. We will keep API publishing disabled pending written authorization.

## Owner submission

Use the existing business identity, app registration and contact email. Check prior correspondence for an open case before filing and append this scope to that case if one exists. Record the case number and the actual permission granted. Enter the existing public client ID only when the form requests it. Keep the client secret, refresh grant and owner token in their configured stores. [Reddit's commercial request form](https://support.reddithelp.com/hc/en-us/requests/new?tf_42139884615700=api_request_type_enterprise_clone&ticket_form_id=14868593862164) · [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy)

## Connection after authorization

Register the exact HTTPS callback `https://dircomedia.com/api/v1/oauth/reddit/callback` against the authorized Reddit app. Once the operator verifies the written approval covers the intended actions, enable the corresponding integration and reconnect with Reddit's consent screen in Dirco Media. Confirm the account, scopes, callback and destination. Test identity first. Only release a specific post after the owner approves its final copy and destination.

## Manual fallback

1. In Dirco Media → Approvals, open the saved Reddit draft. Copy the text into Reddit's normal signed-in interface. Keep the queued record pending during review.
2. Read the target community's current rules. For a correction to an existing thread, use a reply or edit in that thread. For a new post, choose a permitted destination and any required flair. Disclose the project's affiliation.
3. Once the owner has approved the final copy and placement, submit once using Reddit's normal controls. Save the resulting permalink with the campaign. Mark the queued API draft as handled using the veto action to prevent subsequent API delivery. If Reddit or the community disallows the post, keep the draft unpublished.
