# What api-grimoire is, and why it exists

## The problem

A product often has one backend and several clients: a website, a mobile app, an admin dashboard. Each client is only meant to use part of the API. The backend describes that with one OpenAPI file per client, called a surface here.

Nothing checks that the client code stays inside its surface and sends what the spec expects. Typical failures:

- An app calls a route that was renamed or removed. It fails at runtime, often only on one screen.
- An app calls a route that exists, but in another surface (a customer app calling an admin route). It works in testing and is a permission bug in production.
- The method is wrong, a required body field is missing, a field is misspelt, a query parameter is dropped.
- A spec change is merged and nobody knows which apps it breaks.
- AI assistants write client code from memory of the API and invent routes and fields that look plausible.

## What it does

It reads your OpenAPI files and scans your app source for API calls, then compares them. It reports:

| Finding | Meaning |
|---|---|
| `unknown_route`, `wrong_surface`, `wrong_method` | The call does not match the spec of its own surface |
| `unknown_field`, `missing_field`, `readonly_field` | The request body does not fit the spec |
| `unknown_query_param`, `missing_query_param` | The query does not fit the spec |
| `param_type_mismatch` | A path value does not fit the parameter type |
| `rule_violation` | The call breaks one of your own rules (methods, tags, paths) |
| `deprecated_call` | The call uses a deprecated operation |
| `dynamic_url` | The URL is built at runtime, so it cannot be checked |
| `unused_operation` | No caller of the operation was found, which is not proof that it is unused |

It also answers `impact` (who calls this operation), `diff` (which calls would a spec change break), and `lint` (are the specs consistent with each other).

## What it can do that others cannot

| Who | What they cannot do |
|---|---|
| A person reviewing code | Read every file of every app on every pull request, every time. |
| An AI assistant | See the whole repo at once. It only sees what fits in its context, so it checks the file in front of it and misses the stray call elsewhere. It can also be talked into saying a route exists. |
| Tests | Cover a route no test happens to call. Contract tests need someone to write a test per route. |
| A type checker with a generated client | Catch raw `fetch` calls, other apps' clients, or the wrong surface. It checks types, not which surface an app is allowed to use. |
| Other call-versus-spec tools | Most compare calls with one spec. This one knows several surfaces, which app belongs to which, and what changed between two versions. |

What it adds is a complete, repeatable, free answer that does not depend on memory or on a model:

- It checks the whole repo every time.
- It gives the same answer on every run, so a failing check means something changed.
- It runs in seconds, so it fits in a pre-commit hook or an agent loop.
- It works on any app language, because it reads text.
- It needs no model, no network and no account, so it is safe to run on private code.

## What it does not do

Be clear about these before relying on it:

- It reads text, so it cannot know the type of a variable. A call through an oddly named client needs `clients:`, an oddly shaped request helper needs `wrappers:`.
- A request body is checked when the code writes it as an object in the call, or in a variable that is not changed afterwards.
- Response checks are heuristic and off by default.
- It does not check status codes, authorisation, or domain rules such as how long a refund is allowed. It enforces who may call what, not what the server does with it.
- Reading code as text can occasionally flag a string that only looks like an API call. `// grimoire-ignore` and a baseline exist for that.

Other tools in the JavaScript world compare code calls to a single spec. api-grimoire is not the first idea of that kind; its angle is surfaces, language independence, a Python install, spec-change impact, and use by AI agents.
