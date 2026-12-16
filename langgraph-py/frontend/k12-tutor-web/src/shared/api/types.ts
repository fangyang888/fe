export type SubjectId = "数学" | "英语";

export type GradeOption =
  | "一年级"
  | "二年级"
  | "三年级"
  | "四年级"
  | "五年级"
  | "六年级";

export type SemesterOption = "上册" | "下册";

export interface TopicMeta {
  key: string;
  title: string;
  domain: string;
  intro_grade: number;
  intro_semester: string;
}

export interface AudioCacheStats {
  total_entries: number;
  total_chars: number;
  total_hits: number;
  total_bytes: number;
  synced_remote_count: number;
  estimated_cost_rmb: number;
  remote_enabled: boolean;
  remote_provider: string;
}

export interface KBStats {
  exists: boolean;
  concept_files: number;
  textbook_files: number;
  total_chunks: number;
}

export interface GamificationProfile {
  student_id: string;
  streak_days: number;
  best_streak: number;
  total_xp: number;
  stars_count: number;
  last_active_date: string;
  badges: string[];
  level: number;
}

export interface ServerFeatures {
  auth_enabled: boolean;
  auth_provider?: "fe_server" | "local";
  invite_required: boolean;
  allow_textbook_pages: boolean;
  enable_video_export: boolean;
  deploy_region: string;
}

export interface AuthUser {
  user_id: string;
  username: string;
  display_name: string;
  student_id: string;
  role: string;
  source?: "fe_server" | "local";
  avatar?: string;
}

export interface AuthMeResponse {
  auth_enabled: boolean;
  auth_provider?: "fe_server" | "local";
  authenticated: boolean;
  invite_required: boolean;
  user: AuthUser | null;
  quota_today: Record<string, number>;
  quota_limits: Record<string, number>;
}

export interface AuthSubmitResponse {
  user: AuthUser;
  token: string;
  auth_provider?: "fe_server" | "local";
}

export type ExamTrackId = "school_sync" | "olympiad_math" | "olympiad_english";

export interface ExemplarUsedSummary {
  exemplar_id: string;
  source_file: string;
  source_page: number;
  question_type: string;
  knowledge_keys: string[];
  trap_type: string;
  prompt_preview: string;
  region?: string;
  track?: string;
}

export interface ExamExemplar {
  exemplar_id: string;
  subject: string;
  grade_num: number;
  semester: string;
  unit_hint: string;
  region?: string;
  track?: string;
  question_type: string;
  prompt: string;
  exact_answer?: string | null;
  verify_expr?: string | null;
  require_unit?: string | null;
  reference_solution: string;
  knowledge_keys: string[];
  difficulty: string;
  trap_type: string;
  audio_script?: string | null;
  source_file: string;
  source_page: number;
  source_kind: string;
  verified_status: string;
  quality_score: number;
  usage_count: number;
  created_at: string;
}

export interface ExemplarSourceStat {
  source_file: string;
  subject: string;
  grade_num: number;
  semester: string;
  count: number;
  latest_at: string;
}

export interface ExemplarStatsResponse {
  db_path?: string;
  total_exemplars: number;
  verified_exemplars: number;
  by_subject: Record<string, number>;
  by_track?: Record<string, number>;
  by_region?: Record<string, number>;
  by_grade: Array<{ subject: string; grade_num: number; semester: string; count: number }>;
  sources: ExemplarSourceStat[];
  recent_imports?: Array<Record<string, unknown>>;
}

export interface ExemplarImportReport {
  import_id: string;
  source_file: string;
  subject: string;
  grade_num: number;
  semester: string;
  region?: string;
  track?: string;
  parse_mode: string;
  pages_processed: number;
  answer_pages_merged: number;
  extracted_count: number;
  added_count: number;
  skipped_duplicate_count: number;
  verified_count: number;
  auto_corrected_count: number;
  provider: string;
  model: string;
  warnings: string[];
  exemplars: ExamExemplar[];
}

export interface OpenSourceSyncItemResult {
  source: string;
  fetched_count: number;
  added_count: number;
  skipped_duplicate_count: number;
  filtered_out_count: number;
  error: string;
}

export interface OpenSourceSyncSummary {
  kb_dir: string;
  sources: OpenSourceSyncItemResult[];
  total_added: number;
  total_duplicates: number;
  bank_total_after: number;
}

export interface SystemInfoResponse {
  lan_url: string;
  llm_mode: string;
  exam_llm_mode?: string;
  tts_mode: string;
  tts_live: boolean;
  audio_stats: AudioCacheStats;
  kb_stats: KBStats;
  exemplar_stats?: ExemplarStatsResponse;
  student_id: string;
  due_mistake_count: number;
  favorite_mistake_count?: number;
  due_vocab_count: number;
  mastered_topic_count: number;
  tracked_topic_count: number;
  learner_facts_count?: number;
  gamification?: GamificationProfile;
  features?: ServerFeatures;
  topics: TopicMeta[];
  english_topics: TopicMeta[];
}

export interface DocDetailResponse {
  doc_id: string;
  kb_id: string;
  node_type: string;
  path: string;
  content: string;
}

/* ==================== Lessons & Syllabus ==================== */
export type LessonKind = "lecture" | "exercise" | "enrichment" | string;

export interface LessonItem {
  lesson_id: string;
  grade: string;
  semester: string;
  subject: string;
  unit_index: number;
  unit_title: string;
  section_index: number;
  section_title: string;
  lesson_kind: LessonKind;
  doc_ids: string[];
  knowledge_keys: string[];
  source_file: string;
  breadcrumbs_path: string;
}

export interface SyllabusResponse {
  subject: string;
  grade: string;
  semester: string;
  count: number;
  allowed_knowledge_keys: string[];
  lessons: LessonItem[];
}

export interface TextbookPageRef {
  page_no: number;
  url: string;
  label: string;
}

export interface CorePointCard {
  title: string;
  summary: string;
  example?: string;
}

export interface MicroQuizItem {
  question: string;
  answer: string;
  explanation?: string;
  knowledge_key?: string;
}

export interface VisualDiagramSpec {
  kind?: string;
  title?: string;
  caption?: string;
  [key: string]: unknown;
}

export interface MathLessonPack {
  lesson: LessonItem;
  student_id: string;
  step1_goal_and_hook: string;
  step2_core_breakdown: string;
  step3_spot_the_mistake: string;
  step4_micro_quiz: MicroQuizItem[];
  step5_memory_chant: string;
  allowed_knowledge_keys: string[];
  evidence_paths: string[];
  core_points: CorePointCard[];
  mistake_case: string;
  mistake_fix: string;
  visual_diagram: VisualDiagramSpec;
  source_file_id: string;
  textbook_pages: number[];
}

export interface PhonicsSegment {
  text: string;
  kind: "consonant" | "short_vowel" | "digraph" | "magic_e" | "compound" | "other";
  tip?: string;
}

export interface WordMemoryAid {
  word: string;
  memory_method: string;
  memory_hook: string;
  pictograph_kind: string;
  phonics_segments: PhonicsSegment[];
}

export interface WordFamilyItem {
  onset: string;
  word: string;
  meaning_cn: string;
}

export interface WordFamilyWheel {
  family_id: string;
  rime: string;
  sound_hint: string;
  chant: string;
  items: WordFamilyItem[];
}

export interface EnglishGrammarChant {
  chant_id: string;
  knowledge_key: string;
  title: string;
  formula: string;
  rhyme_lines: string[];
  examples: string[];
  pitfall_warning: string;
  tts_text: string;
}

export interface RhythmChantLine {
  en: string;
  cn: string;
  beats: string;
}

export interface UnitRhythmChant {
  title: string;
  bpm: number;
  lines: RhythmChantLine[];
  full_tts_text: string;
}

export interface EnglishMemoryKitResponse {
  grammar_chants: EnglishGrammarChant[];
  word_families: WordFamilyWheel[];
  word_aids: WordMemoryAid[];
}

export interface WordCard {
  word: string;
  phonetic?: string;
  meaning_cn: string;
  phonics_split?: string;
  example_sentence?: string;
  example_cn?: string;
  knowledge_key?: string;
  audio_key_normal?: string;
  audio_key_slow?: string;
  memory_method?: string;
  memory_hook?: string;
  pictograph_kind?: string;
  phonics_segments?: PhonicsSegment[];
}

export interface DialogueTurn {
  speaker: string;
  text: string;
  voice?: string;
  pause_after_ms?: number;
}

export interface EnglishLessonPack {
  lesson: LessonItem;
  student_id: string;
  step1_listening_warmup: string;
  step2_word_cards: WordCard[];
  step3_dialogue_turns: DialogueTurn[];
  step4_spot_the_mistake: string;
  mistake_case: string;
  mistake_fix: string;
  step5_micro_quiz: ExamQuestion[];
  memory_chant: string;
  unit_rhythm_chant?: UnitRhythmChant | null;
  grammar_chants?: EnglishGrammarChant[];
  word_families?: WordFamilyWheel[];
  allowed_knowledge_keys: string[];
  evidence_paths: string[];
  source_file_id: string;
  textbook_pages: number[];
}

export interface TeachLessonResponse {
  subject?: string;
  pack: MathLessonPack | EnglishLessonPack;
  markdown: string;
  textbook_pages: TextbookPageRef[];
}

export interface CheckQuizResponse {
  passed: boolean;
  awarded_score?: number;
  max_score?: number;
  feedback: string;
  mistake_types?: string[];
}

export interface HintResponse {
  hint_level: number;
  hint_title: string;
  hint_content: string;
  follow_up_check: string;
  reveals_final_answer: boolean;
}

/* ==================== Exam & Grading ==================== */
export type K12QuestionType =
  | "choice"
  | "fill_blank"
  | "calculation"
  | "word_problem"
  | "reading_writing"
  | "listening_choice"
  | "dictation"
  | "sentence_order";

export interface RubricStep {
  step_id: string;
  description: string;
  max_score: number;
  rule_hint?: string;
}

export interface ExamQuestion {
  question_id: string;
  seq_no: number;
  question_type: K12QuestionType;
  prompt: string;
  max_score: number;
  knowledge_keys: string[];
  source_doc_ids?: string[];
  exact_answer?: string | null;
  require_simplified?: boolean;
  require_unit?: string | null;
  rubric_steps?: RubricStep[];
  reference_solution?: string;
  audio_script?: string | null;
  audio_voice?: string;
  audio_rate?: number;
  audio_repeat?: number;
  audio_play_limit?: number | null;
  accepted_answers?: string[];
  visual_diagram?: VisualDiagramSpec;
}

export interface ExamPaper {
  paper_id: string;
  title: string;
  student_id: string;
  grade: string;
  subject: string;
  questions: ExamQuestion[];
  student_answers?: Record<string, string>;
}

export interface VerificationAuditEntry {
  question_id: string;
  verify_expr?: string;
  original_answer?: string;
  verified_answer?: string;
  status: string;
  note?: string;
}

export interface ExamPrintOptions {
  include_answer_key: boolean;
  answer_key_only: boolean;
  layout: "standard" | "compact" | "drill_grid";
  workspace_size: "compact" | "normal" | "spacious";
  show_binding_line: boolean;
  show_student_info: boolean;
  show_answer_lines: boolean;
  show_diagrams: boolean;
  show_knowledge_tags: boolean;
  duration_minutes?: number | null;
  auto_print?: boolean;
}

export interface GenerateExamResponse {
  subject?: string;
  paper: ExamPaper;
  student_paper_md: string;
  teacher_key_md?: string;
  common_pitfalls?: Record<string, string>;
  verification_audit: VerificationAuditEntry[];
  rejected_out_of_syllabus: number;
  audio_urls?: Record<string, string>;
  sample_answers: Record<string, string>;
  generation_source?: string;
  generation_provider?: string;
  generation_model?: string;
  fallback_reason?: string;
  source_mistake_count?: number;
  exemplars_used?: ExemplarUsedSummary[];
  personalized_checklist?: string[];
  applied_memory_facts?: string[];
  kb_references_used?: string[];
  blueprint_summary?: string;
  critic_notes?: string[];
  region?: string;
  track?: string;
}

export interface StepEvaluation {
  step_id: string;
  description?: string;
  max_score: number;
  awarded_score: number;
  status: "full" | "partial" | "missing" | "incorrect" | string;
  student_quote?: string;
  comment: string;
}

export interface QuestionGradingResult {
  question_id: string;
  seq_no: number;
  question_type: K12QuestionType;
  prompt: string;
  student_answer: string;
  awarded_score: number;
  max_score: number;
  is_full_score: boolean;
  grading_method: string;
  grading_provider?: string;
  grading_model?: string;
  needs_human_review?: boolean;
  step_evaluations: StepEvaluation[];
  mistake_types: string[];
  knowledge_keys: string[];
  evidence_doc_ids: string[];
  evidence_paths: string[];
  kid_friendly_feedback: string;
  rewrite_demo?: string;
}

export interface ExamGradingReport {
  paper_id: string;
  title: string;
  student_id: string;
  grade: string;
  subject: string;
  total_score: number;
  max_score: number;
  accuracy_rate: number;
  question_results: QuestionGradingResult[];
  weak_knowledge_ranking: string[];
  mistake_type_distribution: Record<string, number>;
  auto_recorded_mistakes: number;
  summary_for_student: string;
  summary_for_parent: string;
  grading_provider?: string;
  grading_model?: string;
}

export interface GradeExamResponse {
  report: ExamGradingReport;
  markdown: string;
}

/* ==================== Mistakes & Coach ==================== */
export type MistakeStatus = "new" | "retrying" | "verifying" | "mastered";

export interface MistakeRecord {
  mistake_id: string;
  student_id: string;
  paper_id: string;
  question_id: string;
  knowledge_key: string;
  mistake_type: string;
  status: MistakeStatus;
  review_stage: number;
  next_review_at: string;
  pitfall_note: string;
  student_answer: string;
  question_snapshot: {
    prompt?: string;
    [key: string]: unknown;
  };
  is_favorite?: boolean;
  favorite_at?: string;
  created_at: string;
  updated_at: string;
}

export interface StudentMastery {
  student_id: string;
  knowledge_key: string;
  mastery_score: number;
  attempt_count: number;
  wrong_count: number;
  last_practiced_at: string;
}

export interface MistakesListResponse {
  student_id: string;
  due_count: number;
  favorite_count?: number;
  total_count?: number;
  favorites_only?: boolean;
  mistakes: MistakeRecord[];
  mastery: StudentMastery[];
  weak_order: string[];
  recent_exams: {
    paper_id: string;
    title: string;
    total_score: number;
    max_score: number;
    accuracy_rate: number;
  }[];
}

export interface RetryPromptCard {
  mistake_id: string;
  knowledge_key: string;
  mistake_type: string;
  prompt: string;
  previous_wrong_answer: string;
  hint: HintResponse;
  status: MistakeStatus;
}

export interface RetryStartResponse {
  card: RetryPromptCard;
  markdown: string;
}

export interface RetryAttemptOutcome {
  mistake: MistakeRecord;
  passed: boolean;
  grading: QuestionGradingResult;
  next_hint: HintResponse | null;
  recommended_prereqs: string[];
  prereq_advice: string;
  pitfall_note: string;
}

export interface RetrySubmitResponse {
  outcome: RetryAttemptOutcome;
  variant_question: ExamQuestion | null;
}

export interface VariantVerifyResponse {
  mistake: MistakeRecord;
  variant_question: ExamQuestion;
  passed: boolean;
  grading: QuestionGradingResult;
  next_review_at: string;
  review_stage: number;
  recommended_prereqs: string[];
  summary_markdown: string;
}

/* ==================== Vocab & TTS ==================== */
export interface VocabDictationItem {
  word: string;
  meaning_cn: string;
  unit_key: string;
  familiarity: number;
  review_stage: number;
  last_wrong_spelling: string;
  audio_key_normal: string;
  audio_key_slow: string;
  audio_url_normal?: string;
  audio_url_slow?: string;
  ease_factor?: number;
  interval_days?: number;
  streak_count?: number;
  quiz_mode?: "dictation" | "audio_to_meaning" | "phonics_fill" | "context_cloze" | string;
  prompt_hint?: string;
  options?: string[];
}

export interface DueVocabResponse {
  student_id: string;
  mode?: string;
  count: number;
  gamification?: GamificationProfile;
  items: VocabDictationItem[];
}

export interface VocabReviewResponse {
  passed: boolean;
  review_stage: number;
  next_review_at: string;
  interval_days?: number;
  ease_factor?: number;
  gamification?: GamificationProfile;
  verify: {
    feedback: string;
    [key: string]: unknown;
  };
}

export interface AudioSyncResponse {
  remote_provider: string;
  uploaded: number;
  downloaded: number;
  skipped: number;
  failed: string[];
}

/* ==================== Study Plan ==================== */
export interface DailyTask {
  day_index: number;
  focus_knowledge_key: string;
  estimated_minutes: number;
  tasks: string[];
  goal_check: string;
}

export interface StudyPlan {
  plan_id: string;
  student_id: string;
  horizon_days: number;
  diagnosis_summary: string;
  priority_knowledge_order: string[];
  daily_schedule: DailyTask[];
  parent_guidance: string[];
}

export interface PlanGenerateResponse {
  subject: string;
  plan: StudyPlan;
  markdown: string;
}

/* ==================== Expand & Deep Dive ==================== */
export interface MemoryFlashcard {
  front: string;
  back: string;
  tag?: string;
}

export interface GraphNeighborNode {
  key: string;
  title: string;
  note?: string;
}

export interface GraphNeighbors {
  prereq?: GraphNeighborNode[];
  contrast?: GraphNeighborNode[];
  extension?: GraphNeighborNode[];
}

export interface ExpansionReport {
  knowledge_key: string;
  topic_title: string;
  grade: string;
  direction: string;
  prereq_keys: string[];
  contrast_keys: string[];
  extension_keys: string[];
  prereq_section: string;
  contrast_section: string;
  extension_section: string;
  evidence_paths: string[];
  graph_neighbors: GraphNeighbors;
  visual_diagram: VisualDiagramSpec;
  memory_chant: string;
  flashcards: MemoryFlashcard[];
}

export interface DeepDiveReport {
  topic: string;
  resolved_knowledge_key: string;
  grade: string;
  dim1_underlying_principle: string;
  dim2_multi_solutions: string;
  dim3_boundary_and_counterexamples: string;
  dim4_traps_and_checklist: string;
  evidence_paths: string[];
  graph_neighbors: GraphNeighbors;
  visual_diagram: VisualDiagramSpec;
  memory_chant: string;
  flashcards: MemoryFlashcard[];
}

export interface ExpandResponse {
  report: ExpansionReport | DeepDiveReport;
  markdown: string;
}

/* ==================== Video Storyboard & Export ==================== */
export interface VideoStoryboard {
  storyboard_id: string;
  title: string;
  subject: string;
  grade: string;
  semester: string;
  lesson_id: string;
  knowledge_keys: string[];
  layout: "math_board" | "english_theater";
  aspect_ratio: "16:9" | "9:16";
  fps: number;
  scenes: Record<string, unknown>[];
  math_verified: boolean;
  math_verification_notes: string[];
  total_duration_ms: number;
  srt_subtitles: string;
}

export interface StoryboardResponse {
  storyboard: VideoStoryboard;
  timings: Record<string, unknown>[];
  stage_url: string;
}

export interface ExportPrerequisites {
  ffmpeg_available: boolean;
  ffmpeg_path: string;
  playwright_available: boolean;
  stage_html_exists: boolean;
  ready: boolean;
  missing: string[];
  install_hint: string;
}

export interface VideoExportResult {
  video_id: string;
  storyboard_id: string;
  title: string;
  width: number;
  height: number;
  fps: number;
  total_frames: number;
  download_mp4_url: string;
  download_srt_url: string;
}

export interface VideoJobStatus {
  job_id: string;
  status: "running" | "done" | "error";
  current_frame: number;
  total_frames: number;
  message: string;
  result: VideoExportResult | null;
  error: string;
}

/* ==================== Tier 1: L2 Memory, Ask Tutor, Photo Grading, Interactive Labs ==================== */
export interface LearnerFact {
  fact_id: string;
  student_id: string;
  category: "error_pattern" | "preference" | "weakness" | "strength" | "hint_style" | string;
  fact_key: string;
  fact_value: string;
  confidence: number;
  source: string;
  updated_at: string;
}

export interface TutorPageContext {
  route?: string;
  lesson_id?: string;
  lesson_title?: string;
  knowledge_keys?: string[];
  selected_text?: string;
}

export interface ChatEvidenceDoc {
  doc_id: string;
  kb_id: string;
  path: string;
  snippet: string;
}

export interface ChatHistoryMessage {
  msg_id: string;
  student_id: string;
  session_id: string;
  role: "user" | "assistant" | string;
  content: string;
  page_context?: TutorPageContext;
  evidence?: ChatEvidenceDoc[];
  created_at: string;
}

export interface AskTutorReply {
  reply_md: string;
  session_id: string;
  detected_knowledge_keys: string[];
  verified_calculations: { expr: string; exact_str: string }[];
  evidence_docs: ChatEvidenceDoc[];
  graph_relations?: string[];
  retrieval_mode?: string;
  suggested_followups: string[];
  used_facts: LearnerFact[];
  new_facts_captured: LearnerFact[];
}

export interface RecognizedQuestionItem {
  seq_no: number;
  question_type: K12QuestionType;
  prompt: string;
  student_handwriting: string;
  exact_answer?: string | null;
  verify_expr?: string | null;
  require_unit?: string | null;
  knowledge_keys: string[];
  confidence: number;
  needs_human_review: boolean;
  review_note: string;
}

export interface PhotoRecognizeResponse {
  paper: ExamPaper;
  student_answers: Record<string, string>;
  items: RecognizedQuestionItem[];
  needs_human_review: boolean;
  recognition_source: string;
  recognition_provider?: string;
  recognition_model?: string;
  verification_notes: string[];
}

export interface PhotoGradeResponse {
  recognition: PhotoRecognizeResponse;
  report: ExamGradingReport;
  markdown: string;
  new_facts_count: number;
}

export interface LabQAReport {
  static_ok: boolean;
  browser_checked: boolean;
  browser_ok: boolean;
  console_errors: string[];
  slider_mutated_dom: boolean | null;
  svg_overlap_warnings: string[];
  visual_review_passed: boolean | null;
  summary: string;
}

export interface InteractiveLabArtifact {
  knowledge_key: string;
  title: string;
  subtitle: string;
  grade: string;
  html: string;
  source: string;
  verified: boolean;
  supports_dual_mode?: boolean;
  qa_report?: LabQAReport | null;
  review_notes: string[];
  cached: boolean;
  updated_at: string;
}

/* ==================== Tier 2: Speaking Coach, Roleplay & Feynman Live Classroom ==================== */
export interface WordPronunciationItem {
  word: string;
  status: "good" | "improve" | "missing" | string;
  tip: string;
}

export interface SpeakingScoreReport {
  record_id: string;
  target_text: string;
  spoken_text: string;
  overall_score: number;
  pronunciation_score: number;
  fluency_score: number;
  completeness_score: number;
  word_feedback: WordPronunciationItem[];
  stress_tip: string;
  encouragement_cn: string;
  evaluator_mode: string;
  gamification?: GamificationProfile;
}

export interface RoleplayScenario {
  scenario_id: string;
  title: string;
  grade_range: string;
  unit_hint: string;
  ai_role: string;
  ai_voice: string;
  student_role: string;
  setting_cn: string;
  target_expressions: string[];
  opening_line: string;
  opening_cn: string;
  suggested_replies: string[];
  max_turns: number;
}

export interface RoleplayTurnReply {
  session_id: string;
  scenario_id: string;
  scenario_title?: string;
  turn_index: number;
  max_turns: number;
  completed: boolean;
  ai_speaker: string;
  ai_reply_en: string;
  ai_reply_cn: string;
  audio_cache_key: string;
  audio_url?: string;
  grammar_tip_cn: string;
  praise_cn: string;
  transcribed_student_reply?: string;
  synced_weak_words?: string[];
  suggested_replies: string[];
  gamification?: GamificationProfile;
}

export interface GradedStorySentence {
  en: string;
  cn: string;
}

export interface StoryWordGlossary {
  word: string;
  meaning_cn: string;
  phonics_segments: PhonicsSegment[];
  memory_method: string;
  memory_hook: string;
  in_vocab_book: boolean;
}

export interface GradedStoryPack {
  story_id: string;
  title: string;
  grade_label: string;
  theme: string;
  target_words: string[];
  sentences: GradedStorySentence[];
  glossary: Record<string, StoryWordGlossary>;
  source: string;
}

export interface ClassroomMessage {
  msg_id: string;
  speaker_id: "owl_teacher" | "xiaomihu" | "xueba_peer" | "student" | string;
  speaker_name: string;
  mood: "happy" | "explain" | "confused" | "lightbulb" | "cheer" | string;
  text: string;
  spotlight: string;
  audio_cache_key: string;
  audio_url?: string;
}

export interface ClassroomTurnResult {
  session_id: string;
  lesson_id: string;
  lesson_title: string;
  subject: string;
  stage: "intro" | "feynman_challenge" | "follow_up" | "mastered" | string;
  resolved: boolean;
  round_count: number;
  misconception_board: string;
  correct_key_idea: string;
  knowledge_keys?: string[];
  unit_title?: string;
  section_title?: string;
  stage_lab_key?: string;
  transcribed_explanation?: string;
  auto_play_queue?: boolean;
  messages: ClassroomMessage[];
  quick_help_chips: string[];
  gamification?: GamificationProfile;
}
