// id 对应教学材料内嵌图编号。reference 是侧栏推荐的异类对照图，与题库无关。
export const slides = [
  {
    id: 1, kind: "benign", reference: 8,
    name: "蜂窝状排列", title: "单层蜂窝状排列",
    cue: "从中央向边缘看，比较相邻的核间距。",
    points: [
      ["排列", "单层蜂窝状平铺，重叠少。"],
      ["核形", "核圆，轮廓光滑，大小相近。"],
      ["背景", "良性涂片中常可见胶质。"],
    ],
    summary: "细胞单层平铺，核大小较一致，彼此重叠少。",
  },
  {
    id: 2, kind: "benign", reference: 5,
    name: "规则圆核", title: "核形规则，染色均匀",
    cue: "放大上方细胞群，比较相邻细胞核的颜色和轮廓。",
    points: [
      ["染色质", "呈均匀细颗粒状，染色偏深，未见毛玻璃样改变。"],
      ["核仁", "小或不明显，未见贴边微核仁。"],
      ["核膜", "轮廓光滑，未见核沟或核内假包涵体。"],
    ],
    summary: "细胞核圆而规则，染色均匀，核仁小或不明显。",
  },
  {
    id: 3, kind: "malignant", reference: 1,
    name: "乳头状结构", title: "乳头状结构",
    cue: "从红色箭头指向的末端往上看，追踪细胞团的分枝。",
    points: [
      ["轴心", "乳头状结构以纤维血管为轴心。"],
      ["表面", "被覆单层或复层立方细胞。"],
      ["形态", "可呈长直状、短棒状或分枝状。"],
    ],
    summary: "沿红色箭头观察乳头状突起和分枝，注意其纤维血管轴心。",
  },
  {
    id: 4, kind: "malignant", reference: 2,
    name: "核沟", title: "核沟",
    cue: "先找方框内的细胞核，再看右侧放大图中的红色箭头。",
    points: [
      ["形态", "核内可见沿长轴延伸的沟纹。"],
      ["成因", "核膜向内凹陷，形成纵向的核沟。"],
      ["判读", "留意沟纹的走向，同时观察其他核特征。"],
    ],
    summary: "红色箭头指向核膜内陷形成的纵向沟纹，右侧为局部放大图。",
  },
  {
    id: 5, kind: "malignant", reference: 2,
    name: "毛玻璃样核", title: "毛玻璃样核（透明核）",
    cue: "看下方虚线箭头所指的核，比较核中央与边缘的染色深浅。",
    points: [
      ["核膜", "细胞核增大，核膜增厚。"],
      ["染色质", "染色苍白，向边缘聚集，呈空泡状或毛玻璃样。"],
      ["伴随表现", "还可见核仁边集和核内假包涵体。"],
    ],
    summary: "核增大，染色质边集，核中央呈毛玻璃样。",
  },
  {
    id: 6, kind: "malignant", reference: 2,
    name: "核内假包涵体", title: "核内假包涵体",
    cue: "找到两支红色箭头所指的圆形结构，沿边界观察一圈。",
    points: [
      ["形态", "核内可见球状的假包涵体，可呈嗜酸性。"],
      ["成因", "细胞质向核内陷入，形成假包涵体。"],
      ["核膜", "同时留意核膜轮廓是否规则。"],
    ],
    summary: "红色箭头指向由细胞质内陷形成的球状核内假包涵体。",
  },
  {
    id: 7, kind: "malignant", reference: 1,
    name: "漩涡状排列", title: "核重叠与漩涡状排列",
    cue: "从细胞团外缘向中心看，追踪细胞核排列方向的变化。",
    points: [
      ["核形", "细胞核增大、拉长。"],
      ["间距", "相邻的细胞核彼此拥挤、重叠。"],
      ["排列", "核围绕中心排列，呈漩涡状或洋葱皮样。"],
    ],
    summary: "细胞核拉长、拥挤，围绕中心形成漩涡状或洋葱皮样排列。",
  },
  {
    id: 8, kind: "malignant", reference: 1,
    name: "核拥挤", title: "核拥挤与重叠",
    cue: "比较细胞团中央和两侧的核间距。",
    points: [
      ["核形", "细胞核增大，呈类圆形或拉长。"],
      ["间距", "细胞核密集，相邻的核相互重叠。"],
      ["排列", "本图没有形成明显的漩涡状图案。"],
    ],
    summary: "细胞核拥挤、重叠，未形成明显的漩涡状排列。",
  },
  {
    id: 9, kind: "malignant", reference: 2,
    name: "微核仁", title: "微核仁与核膜增厚",
    cue: "先看左下角的正常对照，再分别观察白色和黄色箭头。",
    points: [
      ["白色箭头", "指向核内细小的核仁。"],
      ["核仁位置", "微核仁可有多个，常偏位、贴近核膜。"],
      ["黄色箭头", "指向增厚的核膜。"],
    ],
    summary: "白色箭头指向微核仁，黄色箭头指向增厚的核膜。左下角为正常对照。",
  },
  {
    id: 10, kind: "malignant", reference: 1,
    name: "砂粒体", title: "砂粒体",
    cue: "沿三支绿色箭头寻找深染的圆形结构，放大观察其轮廓。",
    points: [
      ["位置", "对比图中左下方与右侧的砂粒体。"],
      ["形态", "观察圆形轮廓和内部的层状纹理。"],
      ["判读", "回看整张涂片，结合细胞排列和核特征判断。"],
    ],
    summary: "绿色箭头标出砂粒体，放大观察深染的圆形结构和层状纹理。",
  },
];

export const groups = [
  { kind: "benign", label: "良性", detail: "甲状腺细胞" },
  { kind: "malignant", label: "恶性", detail: "甲状腺乳头状癌" },
].map(group => ({ ...group, items: slides.filter(slide => slide.kind === group.kind) }));

export function comparisonFor(slide) {
  const other = slides.find(item => item.id === slide.reference);
  return slide.kind === "benign" ? { benign: slide, malignant: other } : { benign: other, malignant: slide };
}
