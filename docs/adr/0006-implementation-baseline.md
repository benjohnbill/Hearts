# Keep three clients on one contract and control separate from execution

On 2026-12-20 the product owner delegated [implementation decisions 6–14](../../SPEC.md#implementation-baseline) and approved the resulting baseline. The decisions cover the implementation plan. They do not grant access to a team repository, authorize live use or establish that a route works within budget.

## Independent clients, shared changes · 6, 8, 11, 14

PC web is a required React and TypeScript application. It is not a view inside either [native app](0005-native-apps-and-implementation.md). A change to a Proposal can affect three clients and the server at once. Use one product repository, OpenAPI for HTTP and shared JSON Schema definitions for the records. Separate repositories would require the team to coordinate those changes across independent histories. A single contract owner and isolated worktrees let coding agents work in parallel without competing edits to the same definitions. Test the old client against the new server before integration. An installed app can lag behind a server release.

## One server codebase, separate hosts · 7, 9, 12

Keep the A–D modules together. Python and FastAPI serve the clients. PostgreSQL stores the work, its next wake time and its revision together. This avoids a second queue that could replay an older instruction. Use explicit transitions rather than model decisions for authority, dispatch and recovery. A committed attempt is not proof of an external effect.

On AWS, put the control API and PostgreSQL on one EC2 host and the execution workers on another. One host for all three would violate the [stop requirement](0004-product-control-boundaries.md) during execution host failure. This choice does not guarantee availability during control host failure. A local Docker Compose run can test recovery logic, not independent hosts, actual AWS cost or availability.

## External effects and acceptance · 10, 13

A provider may support a write without a condition on the target revision. A provider adapter must expose that difference before dispatch. Start Google checks with the official [Workspace CLI](https://developers.google.com/workspace/guides/workspace-cli). Its command definitions can change at runtime. Do not infer permission or safe retries from the command name.

Separate the merge decision from proof on each route. A synthetic calendar can prove that the worker refuses a second attempt. It cannot prove what a real calendar did. A human reviews and integrates the change. The [proof rules](../../SPEC.md#quality-and-proof) still apply to every platform and provider.
