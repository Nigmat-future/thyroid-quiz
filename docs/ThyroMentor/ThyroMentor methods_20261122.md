# ThyroMentor — Methods

**Document Title:** ThyroMentor methods  
**Date:** 2026-11-22 (November 22, 2026)  
**Version:** Working Draft v1.0 (Implemented Pipeline + Prospective Trial Protocol)  
**Companion Figure:** [Figure 1 · ThyroMentor Study Design](../../output/gemini4_16dim/fig1_thyromentor_nature.png)

> **Drafting note:** All dataset counts, 16-dimension scoring procedures, calibration metrics, probability-mapping formulas, and web-platform engineering mechanisms documented below are verified directly against the implemented codebase and frozen outputs as of **2026-11-22**. Prospective educational trial parameters not yet finalized (e.g., exact curated subset size, student sample size, IRB approval number, delayed retention interval) are explicitly marked with `[PLACEHOLDER: ...]` and should be filled upon protocol lock.

---

## Methods

### Study overview

To evaluate how graded exposure to explainable artificial intelligence (AI) affects cytological skill acquisition among novice medical learners, we developed **ThyroMentor**, a web-based thyroid fine-needle aspiration (FNA) cytology teaching and assessment platform paired with an offline-frozen, dual-layer AI engine, and designed a four-arm parallel dose-response educational trial (**Fig. 1a–d**). Rather than comparing only unassisted learning against continuous AI assistance—which conflates live decision support with durable skill acquisition—the workflow combines four linked components: (i) multi-center FNA ROI assembly and expert curation of a novice-friendly teaching library (**Fig. 1a**); (ii) offline generation and statistical calibration of ThyroMentor five-class ordinal probabilities and cytological rationales (**Fig. 1a,b**); (iii) stratified randomization across four AI-assistance doses (100%, 60%, 30%, and 0%) utilizing a single-item, three-stage interaction protocol that locks each learner's independent reading prior to AI reveal (**Fig. 1c**); and (iv) unaided post-training transfer and delayed retention testing to dissociate immediate AI gain from independent learning and automation bias (**Fig. 1d**).

---

### Multi-center thyroid FNA cytology cohort and teaching case curation

#### Source ROI image pool
The source image pool comprises **2,863** thyroid FNA cytology region-of-interest (ROI) records corresponding to **2,859** unique SHA-256 content-addressed images collected across **7** clinical centers in China, all paired with histopathology-confirmed binary reference standards (benign vs. malignant). Specifically, the pool integrates two curated multi-center packs:

1. **Web-2000 multi-center test pack (`n = 2,000` ROIs):** 1,528 benign and 472 malignant thyroid FNA ROIs partitioned into 20 sequential batches of 100 images.
2. **Supplementary multi-center malignant pack (`n = 863` ROIs):** additional pathology-confirmed malignant ROIs sampled at approximately 50 cases per participating center across all 7 centers to ensure balanced malignant representation across institutional staining and imaging profiles.

Every image is stored once under its cryptographic SHA-256 digest (`storage_teach/images/<sha256[:2]>/<sha256>.<ext>`) to guarantee byte-level deduplication and exact traceability between raw images, AI outputs, and learner records.

#### Expert curation of the classic teaching library
Because raw multi-center FNA repositories contain preparation artifacts, paucicellular smears, and extreme borderline lesions that can impede early pattern recognition, an expert cytopathology review stage is applied to filter the ~2,800-image source pool into a classic, novice-friendly teaching library (`[PLACEHOLDER: N = 1,000 curated cases assumed; confirm final benign/malignant ratio, inclusion/exclusion criteria, and number of expert reviewers / consensus adjudication rule]`). Selected cases are stratified by histopathology label, cytological difficulty, and center of origin into difficulty-balanced training batches (`[PLACEHOLDER: e.g., 10 batches × 100 cases or 20 batches × 50 cases]`), ensuring comparable difficulty across sequential batches for longitudinal learning-curve analysis.

---

### ThyroMentor dual-layer AI engine

#### Motivation
Conventional deep-learning classifiers output numerical risk scores without explicit cytological reasoning, limiting their instructional value for novices, whereas general multimodal large language models (LLMs) provide rich morphological narratives but yield poorly calibrated risk estimates and low sensitivity when queried directly for malignancy labels. To provide both interpretable cytological teaching cues and statistically calibrated five-class probabilities, ThyroMentor decouples morphological feature extraction from risk calibration into two sequential offline modules.

#### Module 1: Blinded 16-dimension cytological feature scoring
Each unique ROI image (`n = 2,859`) was evaluated offline using `google/gemini-4-hydrogen` under a strictly blinded structured prompt (`prompt_version = "gemini4_16dim_v1"`) with no access to histopathology labels, patient metadata, or center identifiers. For every image, the model scored **16 established thyroid FNA cytological features** (derived from Bethesda/papillary thyroid carcinoma diagnostic criteria; **Table 1**) on an integer scale from `0` (absent) to `10` (very prominent), accompanied by a concise Chinese morphological note (≤20 characters per dimension). Conditioned on these 16 dimension scores, the model additionally produced an integer overall `malignancy_degree` (0–10), a qualitative self-reported `confidence_level` (`high`, `medium`, or `low`), three concise cytological cues (`key_features`), and a 1–2 sentence benign/malignant summary (`rationale`).

**Table 1. Sixteen cytological dimensions scored by ThyroMentor (0–10 scale).**

| # | English Cytological Feature | Chinese Descriptor |
|---:|---|---|
| 1 | Cells arranged in papillae and/or monolayers | 细胞乳头状/单层排列 |
| 2 | Cellular swirls ("onion-skin" or "cartwheel" patterns) | 细胞漩涡排列 |
| 3 | Enlarged and crowded nuclei, often molded | 核增大拥挤 |
| 4 | Oval or irregularly shaped nuclei | 核卵圆或不规则 |
| 5 | Longitudinal nuclear grooves | 核纵沟 |
| 6 | Intranuclear cytoplasmic pseudoinclusions (INCIs) | 核内假包涵体 |
| 7 | Pale nuclei with powdery chromatin | 核淡染粉状染色质 |
| 8 | Thick nuclear membranes | 核膜增厚 |
| 9 | Marginally placed micronucleoli, solitary or multiple | 边缘微核仁 |
| 10 | Psammoma bodies | 砂粒体 |
| 11 | Multinucleated giant cells | 多核巨细胞 |
| 12 | Variable amount of colloid (stringy, ropy, or "bubblegum"-like) | 胶质变化 |
| 13 | "Hobnail" cells | 钉突细胞 |
| 14 | Oncocytic (Hürthle cell) metaplasia | 嗜酸细胞化生 |
| 15 | Squamoid metaplasia | 鳞状化生 |
| 16 | "Histiocytoid" cells | 组织细胞样细胞 |

#### Module 2: Leak-free probability calibration and five-class ordinal mapping
Direct uncalibrated LLM judgments exhibited limited discrimination on the pooled 2,859-image cohort (raw `malignancy_degree` AUC = `0.7622`; binary accuracy = `70.45%`; sensitivity = `45.39%`; specificity = `92.34%`). To derive calibrated posterior malignancy probabilities without data leakage across patients or duplicate ROIs, we fitted an L2-regularized logistic regression pipeline (`StandardScaler` + `LogisticRegression(C = 1.0, max_iter = 1000)`) on the 17 structured numerical outputs (`s1–s16` plus `malignancy_degree`) across all **2,859** unique images (`1,333` malignant, `1,526` benign) using **5-fold `StratifiedGroupKFold`** (`random_state = 42`). Grouping was enforced by patient `case_id` whenever present and by `image_sha256` otherwise, ensuring that multiple ROIs from the same patient never crossed training and validation folds.

Out-of-fold (OOF) calibrated malignancy probability $p = \hat{P}(\text{malignant} \mid \mathbf{x}_{16}, d)$ substantially improved both discrimination and calibration across the pooled cohort (**AUC = `0.8932`**, **Brier score = `0.1296`**, **10-bin expected calibration error [ECE] = `0.0287`**, accuracy = `82.06%`, sensitivity = `78.24%`, specificity = `85.39%`), with consistent performance on Web-2000 (**AUC = `0.8831`**, accuracy = `83.60%`, sensitivity = `77.97%`, specificity = `85.34%`) and the supplementary malignant pack (mean predicted $p = 0.7174$, sensitivity at $p \ge 0.5$ = `78.45%`).

To align AI outputs directly with the five-tier clinical reading scale (`Definitely benign` / 确定不是癌, `Probably benign` / 倾向不是癌, `Uncertain` / 不确定, `Probably malignant` / 倾向是癌, `Definitely malignant` / 确定是癌) without introducing arbitrary temperature hyperparameters, each calibrated $p \in [0, 1]$ was mapped to a unimodal five-class ordinal probability distribution using the **Binomial ordinal link** ($n = 4$):

$$P(K = k \mid p) = \binom{4}{k} p^{k} (1 - p)^{4-k}, \qquad k \in \{0, 1, 2, 3, 4\}$$

This parameter-free mapping guarantees three exact properties: (i) the five class probabilities sum strictly to `1.0000`; (ii) the expected normalized malignancy index equals the calibrated posterior exactly ($\mathbb{E}[K/4] = p$); and (iii) the modal class ($\arg\max_k P(K=k \mid p)$) transitions strictly at the symmetric probability boundaries `0.20`, `0.40`, `0.60`, and `0.80`, ensuring **100% concordance** between the displayed five-class probability distribution and the headline `suggested_label` (**Table 2**, **Fig. 1b**). Under our Option 1A integration policy, the headline `suggested_label` is derived from this calibrated five-class peak while preserving the original LLM `confidence_level`, three morphological cues (`features`), and natural-language `rationale` verbatim.

**Table 2. Five-fold out-of-fold calibration across the five ThyroMentor ordinal tiers (`n = 2,859` unique ROIs).**

| Ordinal Tier (`suggested_label`) | Calibrated $p$ Range | ROIs (`n`) | Mean Predicted $p$ | Observed Malignancy Rate |
|---|---|---:|---:|---:|
| Definitely benign (确定不是癌) | `[0.00, 0.20)` | 969 | 8.94% | **8.46%** |
| Probably benign (倾向不是癌) | `[0.20, 0.40)` | 417 | 29.42% | **25.90%** |
| Uncertain (不确定) | `[0.40, 0.60)` | 376 | 49.61% | **55.05%** |
| Probably malignant (倾向是癌) | `[0.60, 0.80)` | 362 | 70.18% | **71.82%** |
| Definitely malignant (确定是癌) | `[0.80, 1.00]` | 735 | 93.13% | **91.97%** |

#### Offline freezing and auditability
All calibrated AI records (`model_name = "ThyroMentor"`, `source_kind = "classifier"`, `prompt_version = "gemini4_16dim_v1_cal_lr5f_ord5"`) are validated against a strict Pydantic schema (`AiSuggestionImport`)—which rejects probability payloads from uncalibrated LLM sources (`source_kind = "llm"`)—and imported offline into the teaching database prior to learner enrollment. Once any learner views an item's AI suggestion (`ai_revealed_at IS NOT NULL`), the backend permanently locks that `AiSuggestion` record against overwrite so every participant across all arms sees identical AI outputs for a given image.

---

### Web-based teaching platform and single-item three-stage interaction protocol

#### Platform architecture
The ThyroMentor web application is built on **FastAPI** and **SQLAlchemy 2** with an isolated SQLite teaching database (`SITE_PROFILE=teaching`, decoupled from research-cohort production databases) and vanilla ES-module frontend assets served directly without external build toolchains. Responsive CSS grid layouts keep the navigation sidebar, zoomable ROI cytology viewer with five-class keyboard shortcuts (`1–5`), and the ThyroMentor panel simultaneously visible on standard desktop viewports (`≥ 1181 px`), with a guided single-column action dock on narrow/mobile screens.

#### Within-item three-stage AI-assisted workflow
To prevent premature anchoring—where viewing AI suggestions before independent inspection suppresses active visual search—every AI-assisted case enforces a **within-item three-stage loop** (`mode = "ai_review"`, **Fig. 1c**) completed sequentially on the same screen:

1. **Stage 1 — Pre-AI independent reading and lock:** The learner inspects the ROI image independently, optionally flags image quality issues (`unclear` or `wrong`), selects one of the five ordered diagnostic grades, and clicks **Lock first answer & view AI**. The server persists and freezes this initial choice into `pre_ai_answer_text` alongside the reveal timestamp (`ai_revealed_at`) and disables the primary option controls so the pre-AI record can never be retroactively altered.
2. **Stage 2 — Mid-AI ThyroMentor reveal:** Immediately upon server lock confirmation, the right-hand ThyroMentor panel reveals the frozen AI suggestion: headline five-class grade, model self-reported confidence indicator, five-class horizontal probability bars (with the modal class highlighted), three morphological cues, and concise cytological rationale.
3. **Stage 3 — Post-AI review and finalization:** After reconciling their own reading with ThyroMentor's cues and probability profile, the learner makes an explicit one-shot final decision—**Keep pre-AI reading**, **Adopt AI suggestion**, or **Revise to another grade** (with an optional free-text disagreement rationale `ai_disagree_reason` when diverging from AI)—and submits via a dedicated `/final` endpoint (`ai_final_at`). Once confirmed, the item is finalized and displays a side-by-side summary (Pre-AI vs. AI vs. Post-AI) with a direct button to advance to the next case.

For unaided items (and all items in the 0% Control arm), learners complete Stage 1 only and advance directly without AI reveal. The platform silently logs per-item active reading duration (`duration_ms`), review flags, revision direction, and timestamps, supporting one-click export of item-level research tables (`/api/teach/export.csv`).

---

### Four-arm dose-response educational trial protocol

#### Participants and ethics
`[PLACEHOLDER: Specify target learner population (e.g., medical undergraduates / pathology or ultrasound residents / novice trainees), inclusion & exclusion criteria, recruitment institutions, target sample size N with statistical power justification, informed consent procedure, and Institutional Review Board (IRB) approval number.]`

#### Baseline assessment and stratified randomization
Prior to training, all enrolled learners complete a standardized **unaided baseline pre-test** (`[PLACEHOLDER: e.g., 50–100 held-out thyroid FNA ROIs with no AI feedback]`) to quantify baseline diagnostic accuracy and AUC. Participants are then randomized (`1:1:1:1`, stratified by baseline pre-test score tertile and training stage `[PLACEHOLDER: confirm block size and randomization seed/system]`) into **four parallel arms** that complete the identical curated teaching library (`[ASSUMED N = 1,000 cases]`):

| Arm | Label | AI-Assisted Share | Training Composition (Assumed 1,000 Cases) | Experimental Role |
|---|---|---:|---|---|
| **Group 1** | Full AI | **100%** | 1,000 AI-assisted / 0 unaided | Evaluate maximum immediate assistance and potential over-reliance |
| **Group 2** | Low-partial AI | **30%** | 300 AI-assisted / 700 unaided | Test low-frequency AI scaffolding with high independent practice |
| **Group 3** | High-partial AI | **60%** | 600 AI-assisted / 400 unaided | Test moderate-to-high scaffolding balance between guidance and autonomy |
| **Group 4** | Control (No AI) | **0%** | 0 AI-assisted / 1,000 unaided | Unassisted self-directed reading benchmark |

In the partial-assistance arms (Group 2: 30% and Group 3: 60%), AI-assisted and unaided items are balanced across batches and benign/malignant ground-truth strata (`[PLACEHOLDER: specify exact schedule — e.g., within-batch random interleaving vs. fading schedule]`), enabling continuous within-training monitoring of unaided reading performance.

#### Post-training unaided transfer and delayed retention testing
Immediately after completing the 1,000-case training curriculum, all four arms complete a **100% unaided immediate post-test** on an unseen held-out multi-center ROI set (`[PLACEHOLDER: e.g., 100–200 unseen cases matched for difficulty and center distribution]`). To assess skill durability rather than transient short-term recall, participants additionally complete a **100% unaided delayed retention test** after a washout period (`[PLACEHOLDER: e.g., 2–4 weeks post-training]`).

---

### Outcomes and statistical analysis plan

All diagnostic metrics are evaluated against histopathology ground truth (primary binary endpoint: malignant vs. benign; ordinal five-class ratings mapped to continuous risk scores `1–5` for ROC-AUC computation). Outcomes are structured across four complementary axes (**Fig. 1d**):

1. **Immediate AI assistance gain (within-item paired effect):** On AI-assisted items, compare Pre-AI locked ratings against Post-AI final ratings using paired ROC-AUC (DeLong test / clustered bootstrap accounting for learner and case cross-classification), binary accuracy, sensitivity, and specificity, stratified by whether ThyroMentor's suggestion is correct or incorrect.
2. **Human–AI decision behavior taxonomy:** Classify every AI-assisted case into four mutually exclusive behavioral states: **helpful correction** (Pre-AI wrong → Post-AI right following correct AI), **automation bias / harmful misguidance** (Pre-AI right → Post-AI wrong following erroneous AI), **correct resistance** (Pre-AI right and maintained despite erroneous AI), and **missed correction** (Pre-AI wrong and unrevised despite correct AI). Adoption rates will be further modeled as a function of ThyroMentor's calibrated probability tier (high-certainty vs. uncertain `40–60%` zone) and learner self-reported experience.
3. **True independent learning curves (longitudinal trajectory):** Model cross-batch performance progression strictly on **AI-uninfluenced readings**—specifically Stage 1 **Pre-AI locked answers** across Groups 1–3 and **unaided items** across Groups 2–4—using generalized linear mixed-effects models (GLMMs) with crossed random effects for learner and case, fixed effects for `arm`, `batch` (linear and spline terms), and `arm × batch` interaction. This directly tests whether observing ThyroMentor's morphological cues improves independent diagnosis on subsequent unseen cases *before* AI is revealed.
4. **Dose-response transfer, retention, and secondary endpoints:** Compare the four arms (`0%` vs. `30%` vs. `60%` vs. `100%`) on the **unaided immediate post-test** and **delayed retention test** adjusting for baseline pre-test performance (ANCOVA / mixed-effects logistic regression). Orthogonal polynomial contrasts (linear and quadratic trends across AI dose) will formally test whether intermediate AI exposure (30% or 60%) outperforms both 0% control and 100% continuous AI ("AI-crutch" / over-reliance hypothesis). Secondary outcomes include per-case reading time (`duration_ms`, log-transformed), five-class confidence calibration (Brier score and overuse/underuse of the `Uncertain` category), and thematic analysis of learner disagreement rationales.

All statistical tests will be two-sided with $\alpha = 0.05$ and multiplicity adjustments (Holm–Bonferroni or Benjamini–Hochberg FDR) for pairwise between-arm comparisons (`[PLACEHOLDER: specify exact statistical software versions, e.g., Python 3.11 / scikit-learn / statsmodels or R 4.x / lme4 / pROC]`).

---

### Pending trial parameters to finalize before submission

| Item | Current Status | Action Needed |
|---|---|---|
| Curated classic teaching set (`N = 1,000`) | Assumed target | Record exact curation inclusion/exclusion rules, reviewer count, final benign/malignant split, and batch size |
| Participant cohort & sample size | Prospective | Fill learner demographics, recruitment sites, power calculation, and IRB protocol ID |
| Partial-AI interleaving rule (30% / 60%) | Protocol design | Confirm uniform random per-batch interleaving vs. progressive fading schedule |
| Pre-test / Post-test / Retention test sets | Protocol design | Specify exact case counts and washout interval (e.g., 2 or 4 weeks) |
| Platform 30%/60% item-level scheduling | Ready to implement | Extend `Attempt` / batch generator to assign per-question AI visibility flags by arm (currently all questions in `ai_review` enable AI) |

---

## 中文核心要点与模块对照（供内部审阅）

1. **已完成并实测落地的部分（可直接写入论文）**：
   - 原始多中心池 **2,863 条记录（2,859 张唯一图，7 家中心）**，全部完成 `google/gemini-4-hydrogen` 盲法 **16 维细胞学打分 + 依据 + 解析**。
   - **ThyroMentor 校准引擎**：基于 `s1–s16 + malignancy_degree` 做 5 折防病例泄漏 `StratifiedGroupKFold` 逻辑回归，全量折外 **AUC = 0.8932**、**ECE = 0.0287**、**Brier = 0.1296**；再通过无超参数 **Binomial(4, p)** 有序连接映射为严格求和为 100% 且与建议等级 100% 一致的五分类概率。
   - **单题三步闭环平台**：独立 `SITE_PROFILE=teaching` 站点与隔离数据库，支持 `AI 前锁定首答 → AI 中查看 ThyroMentor 五分类概率与依据 → AI 后复核定稿`，离线冻结防篡改并自动记录耗时与改判方向。
2. **待后续实验推进时回填的 `[PLACEHOLDER]`**：
   - 人工筛选 1,000 张经典教学片的具体纳排标准与专家共识规则；
   - 受试学生招募规模、伦理批件号、前测/后测/留存测试题量与间隔周数；
   - 网站后端后续需要按分组自动分配 **30% / 60% 题目级 AI 开关**（目前平台已支持 100% 与 0%，补一个“按组/按比例给单题打 `ai_enabled` 标记”即可完整跑四臂实验）。
