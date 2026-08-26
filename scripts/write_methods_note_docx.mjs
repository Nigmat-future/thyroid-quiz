/**
 * Write a Chinese methods note covering expert majority consensus
 * and Robustness Learning curve adjustment.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  AlignmentType,
  Document,
  HeadingLevel,
  Packer,
  Paragraph,
  TextRun,
} from "docx";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const outPath = path.join(
  root,
  "output",
  "专家团多数一致与校正学习曲线说明.docx",
);

function p(text, opts = {}) {
  return new Paragraph({
    spacing: { after: 160, line: 360 },
    ...opts,
    children: [
      new TextRun({
        text,
        font: "Arial",
        size: 22,
        ...opts.run,
      }),
    ],
  });
}

function h1(text) {
  return new Paragraph({
    heading: HeadingLevel.HEADING_1,
    spacing: { before: 240, after: 160 },
    children: [new TextRun({ text, font: "Arial", size: 28, bold: true })],
  });
}

function h2(text) {
  return new Paragraph({
    heading: HeadingLevel.HEADING_2,
    spacing: { before: 200, after: 120 },
    children: [new TextRun({ text, font: "Arial", size: 24, bold: true })],
  });
}

function bullet(text) {
  return new Paragraph({
    spacing: { after: 80, line: 340 },
    indent: { left: 360 },
    children: [new TextRun({ text: `• ${text}`, font: "Arial", size: 22 })],
  });
}

const doc = new Document({
  styles: {
    default: { document: { run: { font: "Arial", size: 22 } } },
  },
  sections: [
    {
      properties: {
        page: {
          size: { width: 11906, height: 16838 },
          margin: { top: 1134, right: 1134, bottom: 1134, left: 1134 },
        },
      },
      children: [
        new Paragraph({
          alignment: AlignmentType.CENTER,
          spacing: { after: 280 },
          children: [
            new TextRun({
              text: "专家团多数一致规则与 Robustness Learning 校正学习曲线说明",
              font: "Arial",
              size: 32,
              bold: true,
            }),
          ],
        }),
        p(
          "本文档说明两处方法学设定：（1）四名专家如何汇总成唯一团队答案；（2）探索性分析中“校正学习曲线 / Robustness Learning”如何校正。对应实现分别在 expert_stack.py 与 explore_robustness_learning.py。",
        ),

        h1("一、专家团：多数一致，禁止均值"),
        h2("1.1 目标"),
        p(
          "四位专家（赵华、霍媛媛、袁莉、范萍）对同一病例给出五档诊断后，必须输出唯一团队答案。不得对四份恶性评分做算术平均（SoftMean），也不得用把平均分当作“团队意见”的逻辑回归 stacking。",
        ),
        h2("1.2 规则（按优先级）"),
        bullet(
          "先把每位专家的评分映射回离散五档答案（0 / 0.3 / 0.5 / 0.7 / 1.0 → 对应五档文本）。",
        ),
        bullet(
          "对四份答案计票。若某一档答案得票 ≥3（即 4:0 或 3:1），团队答案取该多数档，团队恶性评分取该档固定分值。",
        ),
        bullet(
          "若五档计票出现最高票并列（典型 2:2），不做分数平均；改为二分类计票：倾向/确定恶性 vs 倾向/确定良性（不确定不计入）。票多的一侧再在该侧内部取众数档作为团队答案。",
        ),
        bullet(
          "若二分类仍平局（或有效票不足），团队答案记为“不确定”，评分 0.5。",
        ),
        h2("1.3 例子"),
        bullet("三人判“倾向是癌”(0.7)，一人判“倾向不是癌”(0.3) → 团队答案=倾向是癌，评分=0.7。"),
        bullet("两人 0.7、两人 0.3 → 五档并列；二分类 2:2 → 不确定 0.5（不取 0.5 作为四人分数的平均，而是明确的不确定档）。"),
        h2("1.4 产物与命名"),
        p(
          "集成图路径仍使用列名 expert_stack_oof 以兼容下游，但 manifest.method 现为 “majority consensus of four readers”。图注统一写 Expert Stack = majority consensus，AI 统一显示为 ThyroPADA（AUC 以 Web-2000 池化结果为准，约 0.922）。",
        ),

        h1("二、Robustness Learning：校正学习曲线如何校正"),
        h2("2.1 图在回答什么"),
        p(
          "fig_robustness_learning 同时展示：（a）医生级稳健性（micro/macro、医生间分布、留一医生）；（b）按答题批次的学习曲线。其中“校正学习曲线”不是随机化试验的因果效应，而是描述性线性概率模型下的批次趋势。",
        ),
        h2("2.2 未校正曲线"),
        p(
          "按 batch_index 分组，直接计算该批准确率（或 AUC）。该曲线会同时混杂：批次推进、病例难度变化、以及不同医生作答构成。",
        ),
        h2("2.3 校正模型（线性概率模型）"),
        p(
          "对每条作答观测，用最小二乘拟合：",
        ),
        p(
          "P(correct) ≈ β0 + β_batch · batch_index + β_diff · case_error_rate + 医生固定效应",
          { run: { italics: true } },
        ),
        bullet(
          "case_error_rate：该 question_id 在全体医生中的错误率（1 − 正确比例），作为病例难度代理。",
        ),
        bullet(
          "医生固定效应：以一名医生为参照的指示变量，吸收医生基线水平差异。",
        ),
        bullet(
          "β_batch：在控制难度与医生后，批次每前进 1 步对应的准确率变化（学习/漂移斜率）。",
        ),
        h2("2.4 校正曲线如何画"),
        p(
          "拟合全体（或年限亚组）系数后，对每一个批次 b：固定难度为全样本病例错误率的中位数，对每位纳入医生预测准确率，再对医生取平均，得到该批的 adjusted_accuracy。因此曲线回答的是：“若病例难度与医生构成保持在可比水平，批次推进时准确率如何变化？”而不是原始混杂后的批均值。",
        ),
        h2("2.5 局限（写进图注/JSON 的同款口径）"),
        bullet("同一医生多条作答非独立；真实聚类单位是医生数，不是答题条数。"),
        bullet("校正学习曲线是描述性 LPM，不等于随机化学习试验。"),
        bullet("病例难度由本数据估计，可能与反馈、批次安排相关。"),

        h1("三、与本次出图改动的对应关系"),
        bullet("主文地理分层：江西 / 广西 / 山东 / 陕西（北京、福建各1人未入地区面板）。"),
        bullet(
          "表现图（年限 / 职称 / 地区）：各医师分层旁并列 ThyroPADA（Web-2000 池化 AUC≈0.922）。",
        ),
        bullet(
          "医院维度改用中心级 AUC 森林图（竖虚线 = ThyroPADA）；三甲/其他二分仅作描述。",
        ),
        bullet("专家团主答案：多数一致；不再用 SoftMean/均值作为团队最终答案。"),
        p(
          `生成时间：${new Date().toISOString()}`,
          { run: { color: "666666", size: 18 } },
        ),
      ],
    },
  ],
});

const buffer = await Packer.toBuffer(doc);
fs.mkdirSync(path.dirname(outPath), { recursive: true });
fs.writeFileSync(outPath, buffer);
console.log(`[ok] wrote ${outPath} (${buffer.length} bytes)`);
