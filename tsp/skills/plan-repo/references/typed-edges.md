# Typed edges: what to look for

## Which type is which

From what the code does:

- `uses` A to B: A calls B's public surface, in another branch. Runtime use is never `depends_on`.
- `implements` A to B: A fulfills an interface, protocol, abstract base or port of B.
- `depends_on` A to B: A is built from B's output (generated client, compiled schema). Refused as
  a cycle, it was a `uses`.
- `supersedes` B to A: A is marked deprecated in favor of B, both present.

No edge for imports inside one node, between parent and child, of third parties, by tests, or for
re-exports. Never `relates_to` or `conflicts_with`.

Imports find `uses`. These three need their own search during step 3. Record each finding with its file and line.

## implements

A type in one folder fulfills an interface, protocol, abstract base or port declared in another folder.

- Python: `class X(Base)` where Base is an ABC or Protocol defined elsewhere; `Base.register(X)`.
- TypeScript and Java: `implements Base`; `extends` an abstract class.
- Go: `var _ Base = (*X)(nil)`, or a constructor returning the interface from another package.
- C#: `class X : IBase`.
- RPC: a server registering a handler for a service generated from a `.proto` or schema in another folder (`RegisterXServer`, `AddXService`, `servicer` classes): the handler implements the schema's service.

## depends_on

A folder is built from another folder's output: generated code, compiled schemas, codegen. Find generators (`genproto.sh`, `protoc`, `openapi-generator`, `prisma generate`, `graphql-codegen`, scripts named `generate*`) and their inputs (`.proto`, OpenAPI, GraphQL, Prisma or SQL schema). The edge runs from the node that owns the code importing the generated output to the node that owns the input. Generated files are excluded from the tree, so the edge starts at their importer, never at them.

## supersedes

Code or docs mark something deprecated and name a replacement that exists in the repository: `@deprecated`, `Deprecated:`, `DeprecationWarning`, `warnings.warn(... deprecated ...)`, `[Obsolete]`, a README or CHANGELOG line. The edge runs from the replacement to the deprecated node.

None of these is ever a reason for a `uses` edge as well, on the same pair.
