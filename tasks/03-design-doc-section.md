Write the "Proposed solution" section of a design doc from the notes below. Return only the section, in Markdown.

Notes:
- problem: mobile app polls /notifications every 30s, 40% of API traffic, battery complaints
- proposal: switch to server-sent events via existing API gateway, fallback to polling at 5 min if SSE fails
- gateway supports SSE since v2.3, we run v2.5
- connection limit per gateway node 50k, we have 6 nodes, peak concurrent users 180k
- rollout: 5% of Android users first, then iOS, behind remote config flag
