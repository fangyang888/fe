import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type {
  EnglishGrammarChant,
  UnitRhythmChant,
  WordFamilyWheel,
} from "@/shared/api/types";
import {
  EnglishMemoryStudio,
  PhonicsWordBadges,
  PictographDoodle,
} from "./EnglishMemoryStudio";

const playSpeechMock = vi.fn();

vi.mock("@/shared/audio/AudioEngineContext", () => ({
  useAudioEngine: () => ({
    playSpeech: playSpeechMock,
  }),
}));

const sampleFamilies: WordFamilyWheel[] = [
  {
    family_id: "fam_ake",
    rime: "-ake",
    sound_hint: "发长音 /eɪk/（Magic E 施魔法）",
    chant: "Make a cake by the lake!",
    items: [
      { onset: "c", word: "cake", meaning_cn: "蛋糕" },
      { onset: "m", word: "make", meaning_cn: "制作" },
    ],
  },
];

const sampleChants: EnglishGrammarChant[] = [
  {
    chant_id: "chant_be_verb",
    knowledge_key: "en_09_be_verb",
    title: "Be 动词三兄弟口诀",
    formula: "I→am / You→are / 单数→is / 复数→are",
    rhyme_lines: ["我用 am 你用 are，is 连着他她它。"],
    examples: ["I am a student."],
    pitfall_warning: "不能说 I is！",
    tts_text: "I am happy.",
  },
];

const sampleRhythm: UnitRhythmChant = {
  title: "🥁 Unit 1 拍手节奏歌谣",
  bpm: 92,
  lines: [
    {
      en: "Clap, clap! Cake, cake!",
      cn: "拍拍手！蛋糕蛋糕！",
      beats: "👏 👏 🎵 🎵",
    },
  ],
  full_tts_text: "Clap, clap! Cake, cake!",
};

describe("EnglishMemoryStudio & PhonicsWordBadges", () => {
  it("renders color-coded phonics blocks and pictograph SVG doodles", () => {
    render(
      <div>
        <PhonicsWordBadges
          segments={[
            { text: "c", kind: "consonant", tip: "辅音" },
            { text: "a", kind: "short_vowel", tip: "元音" },
            { text: "k", kind: "consonant", tip: "辅音" },
            { text: "e", kind: "magic_e", tip: "Magic E" },
          ]}
        />
        <PictographDoodle kind="bed" />
      </div>
    );

    expect(screen.getByLabelText("自然拼读彩色音块")).toBeInTheDocument();
    expect(screen.getByLabelText("bed 象形图")).toBeInTheDocument();
  });

  it("switches across Word Family Wheel, Rhythm Chant, and 3-Second Grammar Chants and speaks words", () => {
    playSpeechMock.mockReset();
    const qc = new QueryClient();

    render(
      <QueryClientProvider client={qc}>
        <EnglishMemoryStudio
          wordFamilies={sampleFamilies}
          grammarChants={sampleChants}
          unitRhythmChant={sampleRhythm}
          ttsLive={false}
        />
      </QueryClientProvider>
    );

    // Click an onset tile in word family wheel -> triggers TTS
    fireEvent.click(screen.getByText("制作"));
    expect(playSpeechMock).toHaveBeenCalledWith(
      "make",
      expect.objectContaining({ voice: "teacher_bilingual" })
    );

    // Switch to Rhythm Chant tab
    fireEvent.click(screen.getByRole("button", { name: /拍手节奏谣/ }));
    expect(screen.getByText("Clap, clap! Cake, cake!")).toBeInTheDocument();

    // Switch to 3-Second Grammar Chants tab
    fireEvent.click(screen.getByRole("button", { name: /3秒语法口诀/ }));
    expect(screen.getByText("Be 动词三兄弟口诀")).toBeInTheDocument();
    expect(screen.getByText(/我用 am 你用 are/)).toBeInTheDocument();
  });
});
