import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { App } from "./App";

function renderAt(path = "/") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

describe("workspace navigation", () => {
  it("redirects the root to notes and marks the active link", async () => {
    renderAt();
    expect(await screen.findByRole("heading", { name: "Your notes" })).toBeVisible();
    expect(
      within(screen.getByRole("navigation", { name: "Main navigation" })).getByRole("link", {
        name: "Notes",
      }),
    ).toHaveAttribute("aria-current", "page");
  });

  it.each([
    ["/notes", "Your notes"],
    ["/graph", "Your knowledge graph"],
    ["/chat", "Ask your notes"],
    ["/notes/new", "New note"],
  ])("supports direct entry at %s", (path, title) => {
    renderAt(path);
    expect(screen.getByRole("heading", { level: 1, name: title })).toBeVisible();
    expect(document.title).toContain("Nodebook");
  });

  it("supports keyboard-only navigation and route focus", async () => {
    const user = userEvent.setup();
    renderAt("/notes");
    await user.tab();
    expect(screen.getByRole("link", { name: "Skip to main content" })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("main")).toHaveFocus();
    // Start at the skip link and Tab through the real DOM navigation order.
    screen.getByRole("link", { name: "Skip to main content" }).focus();
    await user.tab(); // brand
    await user.tab(); // new note
    await user.tab(); // notes
    await user.tab(); // graph
    expect(screen.getByRole("link", { name: "Knowledge graph" })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("heading", { name: "Your knowledge graph" })).toBeVisible();
    expect(screen.getByRole("main")).toHaveFocus();
    expect(document.title).toBe("Knowledge graph · Nodebook");
    const nav = screen.getByRole("navigation", { name: "Main navigation" });
    within(nav).getByRole("link", { name: "Knowledge graph" }).focus();
    await user.tab();
    expect(within(nav).getByRole("link", { name: "Ask your notes" })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("heading", { name: "Ask your notes" })).toBeVisible();
    expect(within(nav).getByRole("link", { name: "Ask your notes" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("keeps the skip link first in the tab order after the root redirect", async () => {
    const user = userEvent.setup();
    renderAt("/");
    await screen.findByRole("heading", { name: "Your notes" });
    expect(screen.getByRole("main")).not.toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Skip to main content" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("link", { name: "Nodebook home" })).toHaveFocus();
  });

  it.each(["/notes/abc", "/notes/new/extra", "/graph/abc", "/chat/abc"])(
    "labels unmatched route %s as not found without an active sidebar link",
    (path) => {
      renderAt(path);
      expect(screen.getByRole("heading", { name: "Page not found" })).toBeVisible();
      expect(document.title).toBe("Page not found · Nodebook");
      expect(
        within(screen.getByRole("navigation", { name: "Breadcrumb" })).getByText("Page not found"),
      ).toHaveAttribute("aria-current", "page");
      expect(screen.getByRole("main", { name: "Page not found" })).toBeVisible();
      const nav = screen.getByRole("navigation", { name: "Main navigation" });
      for (const link of within(nav).getAllByRole("link")) {
        expect(link).not.toHaveAttribute("aria-current");
        expect(link).not.toHaveClass("active");
      }
    },
  );

  it("keeps Notes selected for its nested editor route", () => {
    renderAt("/notes/new");
    expect(
      within(screen.getByRole("navigation", { name: "Main navigation" })).getByRole("link", {
        name: "Notes",
      }),
    ).toHaveAttribute("aria-current", "page");
  });

  it("offers a working recovery link for unknown pages", async () => {
    const user = userEvent.setup();
    renderAt("/missing");
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeVisible();
    await user.click(screen.getByRole("link", { name: "Back to your notes" }));
    expect(screen.getByRole("heading", { name: "Your notes" })).toBeVisible();
  });
});
