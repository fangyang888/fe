import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FlashcardDeck } from "./FlashcardDeck";

describe("FlashcardDeck", () => {
  it("flips between question front and answer back on click", () => {
    render(
      <FlashcardDeck
        flashcards={[
          {
            tag: "避坑口诀",
            front: "同分母分数相加，分母要相加吗？",
            back: "分母不变，只把分子相加！",
          },
        ]}
      />
    );

    expect(
      screen.getByText(/同分母分数相加，分母要相加吗/)
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByText(/分母不变，只把分子相加/)).toBeInTheDocument();
  });
});
