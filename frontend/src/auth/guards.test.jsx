import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Can, PublicOnly, RequireAuth, RequirePermission, safeNext } from "./guards";
import { useAuth } from "./AuthContext";

vi.mock("./AuthContext", () => ({ useAuth: vi.fn() }));

function signedInAs(status, permissions = []) {
  const set = new Set(permissions);
  useAuth.mockReturnValue({ status, can: (p) => set.has(p), canAny: (...ps) => ps.some((p) => set.has(p)) });
}

function WhereAmI() {
  const location = useLocation();
  return <p>at {location.pathname}{location.search}</p>;
}

const at = (path, element) => render(
  <MemoryRouter initialEntries={[path]}>
    <Routes>
      <Route path="/login" element={<WhereAmI />} />
      <Route path="/" element={<p>home</p>} />
      <Route path="*" element={element} />
    </Routes>
  </MemoryRouter>,
);

beforeEach(() => useAuth.mockReset());

describe("RequireAuth", () => {
  it("sends visitors to sign-in, remembering where they wanted to go", () => {
    signedInAs("anonymous");
    at("/employees?search=ana", <RequireAuth><p>secret</p></RequireAuth>);
    expect(screen.getByText("at /login?next=%2Femployees%3Fsearch%3Dana")).toBeInTheDocument();
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
  });

  it("waits while the session is being checked", () => {
    signedInAs("loading");
    at("/employees", <RequireAuth><p>secret</p></RequireAuth>);
    expect(screen.getByRole("status")).toHaveTextContent("Checking your session");
  });

  it("shows the page to signed-in users", () => {
    signedInAs("authenticated");
    at("/employees", <RequireAuth><p>secret</p></RequireAuth>);
    expect(screen.getByText("secret")).toBeInTheDocument();
  });
});

describe("PublicOnly", () => {
  it("sends signed-in users from the sign-in page into the app", () => {
    signedInAs("authenticated");
    at("/register", <PublicOnly><p>register form</p></PublicOnly>);
    expect(screen.getByText("home")).toBeInTheDocument();
  });

  it("after signing in, goes to the page the visitor first asked for", () => {
    signedInAs("authenticated");
    render(
      <MemoryRouter initialEntries={["/login?next=%2Fjobs%3Fstatus%3Dopen"]}>
        <Routes>
          <Route path="/login" element={<PublicOnly><p>sign-in form</p></PublicOnly>} />
          <Route path="*" element={<WhereAmI />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("at /jobs?status=open")).toBeInTheDocument();
  });

  it("shows the form to visitors", () => {
    signedInAs("anonymous");
    at("/register", <PublicOnly><p>register form</p></PublicOnly>);
    expect(screen.getByText("register form")).toBeInTheDocument();
  });
});

describe("safeNext", () => {
  it.each([
    ["/employees?search=ana", "/employees?search=ana"],
    [null, "/"],
    ["", "/"],
    ["https://evil.example.com", "/"],
    ["//evil.example.com", "/"],
    ["/\\evil.example.com", "/"],
    ["javascript:alert(1)", "/"],
  ])("%s -> %s", (next, expected) => expect(safeNext(next)).toBe(expected));
});

describe("RequirePermission and Can", () => {
  it("shows the page only with the permission", () => {
    signedInAs("authenticated", ["employees:read"]);
    at("/employees", <RequirePermission perm="employees:read"><p>employees</p></RequirePermission>);
    expect(screen.getByText("employees")).toBeInTheDocument();
  });

  it("explains a missing permission instead of showing the page", () => {
    signedInAs("authenticated", ["profile:own"]);
    at("/admin/users", <RequirePermission perm="users:read"><p>users</p></RequirePermission>);
    expect(screen.getByText("You don't have access to this page")).toBeInTheDocument();
    expect(screen.queryByText("users")).not.toBeInTheDocument();
  });

  it("accepts any one of several permissions", () => {
    signedInAs("authenticated", ["roles:manage"]);
    at("/admin/roles", <RequirePermission any={["roles:read", "roles:manage"]}><p>roles</p></RequirePermission>);
    expect(screen.getByText("roles")).toBeInTheDocument();
  });

  it("Can hides a control, or shows the fallback", () => {
    signedInAs("authenticated", []);
    render(<Can perm="employees:delete" fallback={<span>read only</span>}><button>Delete</button></Can>);
    expect(screen.queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
    expect(screen.getByText("read only")).toBeInTheDocument();
  });
});
