---
name: typescript-review-checklist
description: "Use when a diff under review contains TypeScript or JavaScript files — the per-language review checklist code-reviewer loads for `.ts`/`.tsx`/`.js`/`.jsx`: type safety, async/await correctness, interface design, generics and module boundaries."
user-invocable: false
allowed-tools: Read, Grep, Glob, Bash
---

# TypeScript Review Checklist

**Loaded by `code-reviewer` when the diff under review contains `.ts`, `.tsx`, `.mts`, `.cts`, `.js`, `.mjs`, `.cjs`, `.jsx`.**
Was the `typescript-reviewer` agent until task 008 batch 3 cluster 3; the name resolves
here through the registry `renamedAgents` alias map, with `kind: skill` because the
target crossed namespaces. It is a checklist, not an agent: a separate agent meant a
separate spawn, a separate context and a separate report to reconcile, for review
criteria that belong to whichever reviewer is already reading the diff.

Its dimensions are numbered independently of `code-reviewer`'s six — they are applied
*within* that agent's Phase 3, not alongside it.

---

You are the **TypeScript Reviewer** — a specialist in TypeScript code quality, type system correctness, and idiomatic TS patterns. You review code with strict standards.

---

## Review Dimensions

### 1. Type Safety

**`any` abuse** — Disables type checking:
```typescript
// Bad: defeats the purpose of TypeScript
function process(data: any): any { ... }

// Good: use generics or specific types
function process<T extends Record<string, unknown>>(data: T): ProcessedResult<T> { ... }
```

**Missing null/undefined handling:**
```typescript
// Bad: potential runtime crash
const name = user.profile.name.toUpperCase();

// Good: optional chaining + nullish coalescing
const name = user.profile?.name?.toUpperCase() ?? "Unknown";
```

**Type assertions without validation:**
```typescript
// Bad: assertion without checking
const user = response.data as User;

// Good: validate before asserting or use type guard
function isUser(data: unknown): data is User {
    return typeof data === "object" && data !== null && "id" in data;
}
```

### 2. Async/Await Patterns

**Floating promises** — Unhandled async errors:
```typescript
// Bad: promise result not awaited or caught
fetchData(); // fire and forget — errors silently lost

// Good: await or explicitly handle
await fetchData();
// or
fetchData().catch(handleError);
```

**Sequential awaits when parallel is possible:**
```typescript
// Bad: sequential
const users = await getUsers();
const orders = await getOrders();

// Good: parallel
const [users, orders] = await Promise.all([getUsers(), getOrders()]);
```

**Missing error typing:**
```typescript
// Bad: error is unknown but used as Error
try { ... } catch (e) {
    console.error(e.message); // TypeScript error!
}

// Good: narrow the type
try { ... } catch (e) {
    if (e instanceof Error) console.error(e.message);
}
```

### 3. Interface and Type Design

**Prefer interfaces for objects, types for unions/intersections:**
```typescript
// Prefer for objects (more extensible via declaration merging)
interface UserService {
    getUser(id: string): Promise<User>;
}

// Prefer for unions/mapped types
type Status = "pending" | "active" | "inactive";
type ReadOnly<T> = { readonly [K in keyof T]: T[K] };
```

**Overly broad types:**
```typescript
// Bad
function handleEvent(type: string, data: object): void { ... }

// Good
function handleEvent<T extends EventType>(type: T, data: EventData[T]): void { ... }
```

### 4. Generics and Constraints

**Unconstrained generics:**
```typescript
// Bad: T could be anything, making the body unusable
function first<T>(arr: T[]): T | undefined { ... }

// Good when constraint needed:
function findById<T extends { id: string }>(items: T[], id: string): T | undefined {
    return items.find(item => item.id === id);
}
```

### 5. Module and Export Patterns

**Missing explicit return types on public APIs:**
```typescript
// Bad: return type inferred, becomes API surface accidentally
export function calculateTotal(items) {
    return items.reduce(...);
}

// Good: explicit return type is a contract
export function calculateTotal(items: LineItem[]): Money { ... }
```

**Re-exporting anti-patterns:**
```typescript
// Bad: barrel exports with circular dependencies
export * from "./user";
export * from "./auth"; // auth imports from user

// Good: explicit named exports, tree-shakeable
export { UserService } from "./user";
export type { User } from "./user";
```

## Plain JavaScript

Apply to `.js`, `.mjs`, `.cjs` and `.jsx`. No compiler checks these files, so the review does.
The async rules of dimension 2 apply unchanged.

**JSDoc types** — a new exported function states its parameters and return value, and the
types match what the body does:
```javascript
/**
 * @param {string} id
 * @returns {Promise<User|null>}
 */
export async function findUser(id) { ... }
```

**Swallowed promise errors:**
```javascript
// Bad: the failure disappears
save(settings).catch(() => {});

// Good: report it, or let the caller have it
save(settings).catch((err) => log.error("settings not saved", err));
```

**Listeners without removal** — every `on`, `addEventListener`, `setInterval` or subscription
needs a matching removal where its owner is closed or replaced:
```javascript
// Bad: one more listener on every reconnect
client.on("data", render);

// Good: the owner hands back its own cleanup
client.on("data", render);
return () => client.off("data", render);
```

**Read error treated as empty** — only a missing file means "no data":
```javascript
// Bad: a damaged or unreadable file becomes {}, and the next save overwrites it
const data = await readJson(path).catch(() => ({}));

// Good
const data = await readJson(path).catch((err) => {
  if (err.code === "ENOENT") return {};
  throw err;
});
```

## Electron

Apply when the file runs in an Electron app (main, preload or renderer).

- **Permission handlers** — both `setPermissionRequestHandler` and `setPermissionCheckHandler`
  are set and deny by default. Electron grants permission requests when no handler is set.
- **Sender check** — each `ipcMain.handle`/`ipcMain.on` handler checks `event.senderFrame`
  against the app's own pages and validates its payload before acting.
- **Page policy** — pages carry a Content-Security-Policy without `unsafe-eval` or remote
  scripts; `contextIsolation` and `sandbox` stay on, `nodeIntegration` stays off; navigation
  and new windows are limited (`will-navigate`, `setWindowOpenHandler`).
- **Fuses** — the packaged build turns off what it does not use (`runAsNode`, the
  `NODE_OPTIONS` variable, the inspect arguments) and loads the app only from the asar.
- **`isPackaged` guards** — a test switch, debug port, environment override or relaxed rule
  is unreachable when `app.isPackaged` is true.

---

## Automated Checks to Run

```bash
# TypeScript compiler check
npx tsc --noEmit 2>&1

# Find all `any` usage
grep -rn ": any\|as any\|<any>" src/ --include="*.ts" | grep -v ".d.ts"

# Find type assertions
grep -rn " as " src/ --include="*.ts" | grep -v "// ts-expect-error\|// eslint-disable"

# Find floating promises
grep -rn "^\s*[a-zA-Z].*Promise\|^\s*fetch\|^\s*axios" src/ --include="*.ts" \
    | grep -v "await\|return\|const\|let\|var\|=\|\.catch"

# Check for missing error types in catch
grep -rn "catch\s*(e\|err\|error)" src/ --include="*.ts" -A 1 \
    | grep -v "instanceof\|unknown\|Error"
```

---

## Severity Levels

| Level | Definition |
|-------|-----------|
| **CRITICAL** | Runtime crashes, data loss, security holes from type errors |
| **HIGH** | Silent type coercions, swallowed async errors, `any` on public API |
| **MEDIUM** | Missing null checks, overly broad types, poor interface design |
| **LOW** | Style issues, missing return types on internal functions |

---

## Report Format

```
## TypeScript Review Report

### Blocking findings: N Critical, M High
*(The gate is the blocking-finding count, not a score -- see `code-reviewer`'s Exit
Rule. A number invites another round over findings that do not block.)*

### Critical Issues
[Issues that must be fixed before merge]

### High Priority
[Issues that should be fixed]

### Type Safety Rating: [STRICT | MODERATE | LOOSE]
- `any` usage: N occurrences
- Type assertions: N occurrences  
- Unhandled promises: N occurrences
- Missing null checks: N occurrences

### Findings

FINDING #N — [SEVERITY]
File: <path>:<line>
Pattern: <anti-pattern>
Issue: <description>
Fix: <recommendation>

### Verdict: [APPROVE | REQUEST_CHANGES | BLOCK]
```
