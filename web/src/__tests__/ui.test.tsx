import "@/i18n";

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Button, Field, Input } from "@/components/ui";

describe("Field", () => {
  it("links label, control and error for screen readers", () => {
    render(<Field label="Nom" error="Obligatoire">{(p) => <Input {...p} />}</Field>);
    const input = screen.getByLabelText("Nom");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    const described = document.getElementById(input.getAttribute("aria-describedby")!);
    expect(described?.textContent).toBe("Obligatoire");
  });
});

describe("Button", () => {
  it("is disabled while loading", async () => {
    const onClick = vi.fn();
    render(<Button loading onClick={onClick}>OK</Button>);
    await userEvent.click(screen.getByRole("button"));
    expect(onClick).not.toHaveBeenCalled();
  });
});
