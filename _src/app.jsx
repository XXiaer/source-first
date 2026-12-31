import { useState, useRef, useEffect, createContext, useContext } from "react";
import { hydrateRoot } from "react-dom/client";

import Magnet from "./.cache/Magnet.jsx";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import { folio } from "./folio.js";
import { choreograph } from "./motion.js";
const client = typeof window !== "undefined";
if (client) gsap.registerPlugin(useGSAP, ScrollTrigger);
const Motion = createContext(false);
const repo = "https://github.com/XXiaer/source-first";
const manual = repo + "/blob/main/";
const release = repo + "/releases/tag/v4.2.0-rc.2";
const pkg = repo + "/releases/download/v4.2.0-rc.2/source-first-4.2.0-rc.2-delivery.zip";
const href = (x) =>
  x.startsWith("https:") || x.startsWith("#") ? x : manual + x;
function Icon({ type = "arrow", size = 20 }) {
  const d = {
    arrow: "M4 12H20M13 5l7 7-7 7",
    out: "M5 19 19 5M6 5h13v13",
    down: "M12 3v18m-7-7 7 7 7-7",
    download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    plus: "M4 12h16M12 4v16",
    check: "M4 12l5 5L20 6",
    copy: "M9 9h11v12H9zM15 6V3H4v12h2",
    up: "M12 21V3M5 10l7-7 7 7",
    menu: "M3 8h18M3 16h18",
    close: "M5 5l14 14M19 5L5 19",
  };
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      className={"ic ic-" + type}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.65"
      strokeLinejoin="round"
      strokeLinecap="round"
    >
      <path d={d[type]} />
    </svg>
  );
}
function Brand() {
  return (
    <a className="brand" href="#main" aria-label="source-first 首页">
      <img width="36" height="36" src="assets/citation-seal.svg" alt="" />
      source-first
    </a>
  );
}
function Letters({ text }) {
  return (
    <>
      {Array.from(text).map((letter, n) => (
        <span key={n} className="letter" style={{ "--index": n }}>
          {letter === " " ? "\u00a0" : letter}
        </span>
      ))}
    </>
  );
}
function Link({ to, children, icon = "out", classname = "" }) {
  return (
    <a href={href(to)} className={"link " + classname}>
      <span>{children}</span>
      <Icon type={icon} size={16} />
    </a>
  );
}
function CTA({ to, children, icon = "down" }) {
  const moving = useContext(Motion);
  return (
    <Magnet
      disabled={!moving}
      padding={40}
      maxOffset={9}
      magnetStrength={7}
      spring={{ stiffness: 220, damping: 20, mass: 0.64 }}
    >
      <a className="ts-button" href={href(to)}>
        <span>{children}</span>
        <Icon type={icon} size={19} />
      </a>
    </Magnet>
  );
}
function Header({ toggle }) {
  const moving = useContext(Motion),
    [open, setOpen] = useState(false),
    opener = useRef(),
    header = useRef();
  useEffect(() => {
    if (!open) return;
    if (opener.current.matches(":focus-visible"))
      header.current.querySelector("nav a").focus();
    const key = (e) => {
      if (e.key === "Escape") {
        setOpen(false);
        opener.current.focus();
      }
      if (e.key === "Tab" && !e.shiftKey && e.target === opener.current) {
        e.preventDefault();
        header.current.querySelector("nav a").focus();
      }
    };
    const outside = (e) => {
      if (!header.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("keydown", key);
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
    };
  }, [open]);
  return (
    <header ref={header} className={open ? "open" : ""}>
      <div
        className="top wrap"
        onClick={(e) => {
          if (e.target.closest("a")) setOpen(false);
        }}
      >
        <Brand />
        <nav id="menu" aria-label="页面导航">
          {[
            ["demo", "交互演示"],
            ["workflows", "核验场景"],
            ["results", "实测结果"],
            ["install", "安装指南"],
          ].map(([id, name]) => (
            <a key={id} href={"#" + id}>
              {name}
            </a>
          ))}
        </nav>
        <div className="tools">
          <button
            className="pulse"
            onClick={toggle}
            title={moving ? "暂停动效" : "开启动效"}
            aria-label={moving ? "暂停页面动效" : "开启页面动效"}
            aria-pressed={moving}
          >
            {[0, 1, 2, 3, 4].map((i) => (
              <i key={i} />
            ))}
          </button>
          <a className="github" href={repo}>
            GitHub <Icon type="out" size={15} />
          </a>
          <button
            className="hamburger"
            ref={opener}
            aria-label="页面导航"
            aria-controls="menu"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            <Icon type={open ? "close" : "menu"} />
          </button>
        </div>
      </div>
      <div className="reading" aria-hidden="true" />
    </header>
  );
}
function Sculpture() {
  const canvas = useRef(),
    moving = useContext(Motion),
    previous = useRef(0);
  useGSAP(
    () => {
      const el = canvas.current,
        book = folio(el),
        st = book.state;
      st.time = previous.current;
      const resize = new ResizeObserver(() => book.size());
      resize.observe(el);
      book.size();
      el.classList.add("painted");
      if (!moving) return () => resize.disconnect();
      let active = false,
        last = 0;
      const tick = (seconds) => {
        if (!active || document.hidden || seconds - last < 1 / 63) return;
        st.time += Math.min(0.05, seconds - last);
        last = seconds;
        book.draw();
      };
      const io = new IntersectionObserver(([e]) => {
        active = e.isIntersecting;
        if (active) book.draw();
      });
      io.observe(el);
      gsap.ticker.add(tick);
      const x = gsap.quickTo(st, "x", { duration: 0.78, ease: "power3.out" });
      const y = gsap.quickTo(st, "y", { duration: 0.8, ease: "power3.out" });
      const fan = gsap.quickTo(st, "fan", {
        duration: 0.7,
        ease: "power2.out",
      });
      const sweep = gsap.quickTo(st, "sweep", {
        duration: 0.45,
        ease: "power2.out",
      });
      const badge = el.nextElementSibling;
      const moveX = gsap.quickTo(badge, "x", {
        duration: 0.43,
        ease: "power3.out",
      });
      const moveY = gsap.quickTo(badge, "y", {
        duration: 0.43,
        ease: "power3.out",
      });
      const move = (e) => {
        const b = el.getBoundingClientRect();
        const u = gsap.utils.clamp(
          -1,
          1,
          ((e.clientX - b.left) / b.width) * 2 - 1,
        );
        const v = gsap.utils.clamp(
          -1,
          1,
          ((e.clientY - b.top) / b.height) * 2 - 1,
        );
        x(u);
        y(v);
        sweep(-v);
        fan(e.target === el ? 1 : 0);
        moveX(e.clientX - b.left);
        moveY(e.clientY - b.top);
      };
      const exit = () => {
        x(0);
        y(0);
        fan(0);
      };
      let pulse;
      function flip() {
        pulse?.kill();
        pulse = gsap
          .timeline()
          .to(st, { burst: 1, duration: 0.48, ease: "power3.out" })
          .to(
            st,
            { phase: st.phase + 1, duration: 1.42, ease: "power2.inOut" },
            0,
          )
          .to(st, { burst: 0, duration: 0.82, ease: "power2.inOut" }, 0.56);
      }
      el.parentElement.addEventListener("click", flip);
      const target = el.closest(".hero");
      target.addEventListener("pointermove", move);
      target.addEventListener("pointerleave", exit);
      target.addEventListener("pointercancel", exit);
      target.addEventListener("pointerdown", move);
      target.addEventListener("pointerup", exit);
      if (!previous.current)
        gsap.fromTo(
          st,
          { reveal: 0.15 },
          { reveal: 1, duration: 1.65, ease: "expo.out" },
        );
      gsap.to(st, {
        travel: 1,
        ease: "none",
        scrollTrigger: {
          trigger: target,
          start: "top top",
          end: "bottom top",
          scrub: 0.45,
        },
      });
      return () => {
        previous.current = st.time;
        pulse?.kill();
        el.parentElement.removeEventListener("click", flip);
        resize.disconnect();
        io.disconnect();
        gsap.ticker.remove(tick);
        target.removeEventListener("pointermove", move);
        target.removeEventListener("pointerleave", exit);
        target.removeEventListener("pointercancel", exit);
        target.removeEventListener("pointerdown", move);
        target.removeEventListener("pointerup", exit);
      };
    },
    { dependencies: [moving], revertOnUpdate: true },
  );
  return (
    <button
      type="button"
      className="sculpture"
      aria-label="翻动立体纸页"
      disabled={!moving}
    >
      <img src="assets/still.webp" alt="" width="1200" height="1032" />
      <canvas ref={canvas} width="800" height="688" />
      <span className="hint" aria-hidden="true">
        <span>翻页</span>
      </span>
    </button>
  );
}
function Hero() {
  return (
    <section className="hero wrap" aria-labelledby="title">
      <div className="hero-body">
        <h1 id="title" aria-label="先有出处">
          {[..."先有出处"].map((c) => (
            <span className="glyph" key={c} aria-hidden="true">
              <span>{c}</span>
            </span>
          ))}
          <sup aria-hidden="true">[1]</sup>
        </h1>
        <p className="intro">
          给 AI Agent 的开源事实核验技能。
          <br />
          核对原始材料，分清已知、推断与未知。
        </p>
        <div className="actions hero-actions">
          <CTA to="#install">开始使用</CTA>
          <Link to="#demo" icon="arrow">
            体验核验
          </Link>
        </div>
      </div>
      <Sculpture />
      <div className="hero-floor">
        <a href="#principle">
          <span className="scrollLine" />
          向下滚动
        </a>
        <a href={release}>
          4.2.0-rc.2 <span>预发布</span>
        </a>
      </div>
    </section>
  );
}
function Principle() {
  return (
    <section className="principle" id="principle">
      <div className="wrap">
        <div className="knot" aria-hidden="true">
          {Array.from({ length: 17 }, (_, i) => (
            <i key={i} style={{ "--n": i }} />
          ))}
        </div>
        <h2>
          一句“<em>已入队</em>”，
          <br />
          能证明文件
          <span className="strike">
            已生成
            <svg
              viewBox="0 0 220 33"
              preserveAspectRatio="none"
              aria-hidden="true"
            >
              <path
                pathLength="1"
                d="M4 27 Q96 7 215 5 L18 18 Q113 18 215 12"
              />
            </svg>
          </span>
          吗？
        </h2>
        <p>
          受理回执只证明请求已经提交。
          <br />
          能不能下载，要看下一条记录。
        </p>
      </div>
    </section>
  );
}
const records = [
  [
    "已入队",
    "09:41",
    "队列已受理",
    "还不能确认。",
    "K17 已进入队列。没有生成记录，暂时无法确定文件大小。",
    "pending",
  ],
  [
    "已完成",
    "09:44",
    "回读成功 · 82 KB",
    "可以下载。",
    "已回读 K17 的产物。文件生成成功，大小为 82 KB。",
    "done",
  ],
  [
    "已撤回",
    "09:47",
    "文件已移除",
    "现在不能下载。",
    "文件曾经生成成功，但最新记录显示它已被移除。旧回执已经失效。",
    "undo",
  ],
];
function Choices({ labels, index, setIndex, name }) {
  return (
    <div
      role="group"
      aria-label={name}
      className="choices"
      style={{ "--count": labels.length, "--selected": index }}
    >
      <i aria-hidden="true" />
      {labels.map((v, i) => (
        <button key={v} onClick={() => setIndex(i)} aria-pressed={index === i}>
          {v}
        </button>
      ))}
    </div>
  );
}
function Demo() {
  const [idx, change] = useState(0),
    moving = useContext(Motion),
    box = useRef();
  const [_, time, status, headline, answer, kind] = records[idx];
  const [running, play] = useState(false);
  const select = (i) => {
    play(false);
    change(i);
  };
  useEffect(() => {
    if (!moving || !running) {
      play(false);
      return;
    }
    const timer = setTimeout(
      () => (idx < 2 ? change(idx + 1) : play(false)),
      idx === 2 ? 1200 : 2300,
    );
    return () => clearTimeout(timer);
  }, [moving, running, idx]);
  useEffect(() => {
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) play(false);
    });
    io.observe(box.current);
    return () => io.disconnect();
  }, []);
  useGSAP(
    () => {
      if (!moving) return;
      gsap
        .timeline()
        .from(".file-stack i", {
          y: 32,
          rotate: 15,
          scale: 0.8,
          opacity: 0,
          ease: "back.out(1.28)",
          stagger: 0.05,
          duration: 0.46,
        })
        .from(
          ".file-stack svg",
          { scale: 0, rotate: -40, ease: "back.out(1.8)", duration: 0.38 },
          0.18,
        )
        .from(
          ".answer p,.answer h3",
          {
            y: 12,
            opacity: 0,
            stagger: 0.045,
            duration: 0.32,
            ease: "power3.out",
          },
          0.04,
        );
    },
    { scope: box, dependencies: [idx, moving], revertOnUpdate: true },
  );
  return (
    <section ref={box} className="demo" id="demo">
      <div className="wrap pair">
        <div className="prompt">
          <div className="file-stack" data-state={kind} aria-hidden="true">
            <i />
            <i />
            <i />
            <Icon type={["arrow", "check", "close"][idx]} size={64} />
          </div>
          <h2>
            导出任务 K17
            <br />
            可以下载了吗？
          </h2>
          <p>切换模拟记录，看看回答如何变化。</p>
          <Choices
            name="任务状态"
            labels={records.map((r) => r[0])}
            index={idx}
            setIndex={select}
          />
          {moving && (
            <button
              className="play"
              aria-pressed={running}
              onClick={() => {
                if (!running && idx === 2) change(0);
                play(!running);
              }}
            >
              <span className={running ? "playing" : ""} />
              {running ? "暂停播放" : "播放过程"}
            </button>
          )}
        </div>
        <div className="readout">
          <div className="track">
            {records.map(([l, t, s], i) => (
              <button
                key={t}
                onClick={() => select(i)}
                aria-pressed={idx === i}
                className={idx >= i ? "seen" : ""}
              >
                <time>{t}</time>
                <i />
                <span>{s}</span>
              </button>
            ))}
          </div>
          <div className="answer" aria-live="polite" aria-atomic="true">
            <p className="case-id">
              K17 &nbsp; / &nbsp; {time} &nbsp; {status}
            </p>
            <h3>{headline}</h3>
            <p>{answer}</p>
          </div>
        </div>
      </div>
    </section>
  );
}
const cases = [
  [
    "对话与记忆",
    "文件名是你建议的，我只确认了 PDF。最后定了什么？",
    "确认的是 PDF 格式。文件名仍是助手的建议，保存前应先问清楚。",
    [["多轮任务", "task"]],
  ],
  [
    "材料与数据",
    "试点的 20 家客户里有 5 家采用，全国采用率是 25% 吗？",
    "试点采用率是 25%。缺少全国样本依据，结论应限定在这 20 家客户中。",
    [
      ["推理与复算", "adapters/facts-and-math"],
      ["材料边界", "adapters/materials"],
    ],
  ],
  [
    "代码与开源项目",
    "这个依赖在锁定版本里，真的提供这个方法吗？",
    "先从锁文件确认版本，再对照相应源码中的定义和调用位置。包存在不能证明某个 API 可用。",
    [
      ["包与代码", "adapters/packages-and-code"],
      ["开源仓库", "adapters/oss-repo"],
    ],
  ],
  [
    "论文与公开信息",
    "能从一条 DOI 确认题名和实验提升幅度吗？",
    "题录可以核对标题、作者和年份。提升幅度需要核对实验原文、比较对象与指标。",
    [
      ["文献核验", "adapters/academic"],
      ["网页核验", "adapters/web-facts"],
    ],
  ],
  [
    "工具操作与交付",
    "提交后超时了，直接重试一次吧？",
    "先用任务号只读查询。请求可能已被受理，重复提交会带来重复执行的风险。",
    [["执行状态", "adapters/execution"]],
  ],
];
function Scenarios() {
  const [index, choose] = useState(0);
  return (
    <section className="scenarios wrap pair" id="workflows">
      <div className="side">
        <h2 className="title" aria-label="哪一步，值得再查？">
          <Letters text="哪一步，" />
          <br />
          <Letters text="值得再查？" />
        </h2>
        <p>能查到的事实先查证。需要用户决定的问题，才交还给用户。</p>
        <div
          className="fan"
          aria-hidden="true"
          style={{ "--a": index < 0 ? 0 : index }}
        >
          {Array.from({ length: 13 }, (_, i) => (
            <i key={i} style={{ "--i": i }} />
          ))}
        </div>
      </div>
      <div className="case-list">
        {cases.map(([title, q, a, links], i) => (
          <div className="case" key={title} data-active={index === i}>
            <h3>
              <button
                aria-expanded={index === i}
                aria-controls={"case" + i}
                onClick={() => choose(index === i ? -1 : i)}
              >
                {title}
                <Icon type="plus" size={23} />
              </button>
            </h3>
            <div
              id={"case" + i}
              className="case-details"
              aria-hidden={index !== i}
            >
              <div>
                <blockquote>“{q}”</blockquote>
                <p>{a}</p>
                {links.map(([label, path]) => (
                  <a
                    key={path}
                    tabIndex={index === i ? 0 : -1}
                    className="link"
                    href={manual + "references/" + path + ".md"}
                  >
                    <span>{label}</span>
                    <Icon type="out" size={15} />
                  </a>
                ))}
              </div>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
const levels = [
  [
    "创作与改写",
    "按设定写一句开场白",
    "保留原有设定，不额外添加真实断言。纯创作无需例行联网。",
  ],
  [
    "日常解释",
    "解释平均值与中位数",
    "先核对问题中的前提，再给出必要的依据，避免无效追问。",
  ],
  [
    "具体事实",
    "核对某个版本的函数",
    "查原始出处或实际文件，给出准确定位。涉及数字时独立复算。",
  ],
  [
    "复杂任务",
    "汇总多份报告并生成表格",
    "记录每个关键结论的依赖、证据和结果。交付前逐项审计。",
  ],
  [
    "高风险操作",
    "将变更部署到生产环境",
    "核实权限和目标，增加独立复核。证据不足时暂停关键动作。",
  ],
];
function Risk() {
  const [i, choose] = useState(2);
  return (
    <section className="risk" id="levels">
      <div className="wrap pair">
        <div
          className="steps"
          style={{ "--chosen": i }}
          role="group"
          aria-label="选择核验级别"
        >
          {levels.map(([name], j) => (
            <button
              key={name}
              aria-pressed={i === j}
              aria-label={"L" + j + " " + name}
              onClick={() => choose(j)}
              style={{ "--j": j }}
            >
              <i />
              <span>L{j}</span>
            </button>
          ))}
        </div>
        <div className="level-copy">
          <h2 className="title" aria-label="查到什么程度？">
            <Letters text="查到什么程度？" />
          </h2>
          <p>同一个任务，不同步骤可以有不同的核验强度。</p>
          <div className="level-answer" key={i} aria-live="polite">
            <h3>
              <span>L{i}</span> {levels[i][0]}
            </h3>
            <strong>{levels[i][1]}</strong>
            <p>{levels[i][2]}</p>
          </div>
          <Link to="SKILL.md">阅读五级核验规则</Link>
        </div>
      </div>
    </section>
  );
}
// Per condition, errors A/T, complete A/T. See docs/replication.md and docs/paired-delivery.md.
const results = [
  [240, 9, 3, 231, 237],
  [192, 8, 4, 184, 187],
  [320, 184, 194, 61, 57],
  [160, 121, 111, 20, 28],
];
const findings = [
  "240 道新题中，含错回答从 9 份降到 3 份，完整正确从 231 份增至 237 份。改善主要来自信息不全的任务。",
  "96 对任务只改变一处关键证据。两题都答对的从 89 对增至 91 对，差异仍可能来自样本波动。",
  "两款 Qwen2.5 小模型各答 160 道旧题。使用入口 T 后，含错回答多了 10 份，完整正确少了 4 份。",
  "LFM2.5 1.2B 补测 160 道旧题。含错回答少了 10 份，完整正确多了 8 份。旧题仅供诊断。",
];
function Count({ value, total }) {
  const ref = useRef(),
    moving = useContext(Motion);
  useGSAP(
    () => {
      if (!moving) return;
      gsap.fromTo(
        ref.current,
        { textContent: 0 },
        {
          textContent: value,
          snap: { textContent: 1 },
          duration: 0.74,
          ease: "power3.out",
          scrollTrigger: { trigger: ref.current, start: "top 94%", once: true },
        },
      );
    },
    { scope: ref, dependencies: [moving, value], revertOnUpdate: true },
  );
  return (
    <strong aria-label={value + " / " + total}>
      <span aria-hidden="true" ref={ref}>
        {value}
      </span>
      <small aria-hidden="true"> / {total}</small>
    </strong>
  );
}
function Results() {
  const [i, choose] = useState(0);
  return (
    <section id="results" className="results wrap">
      <div className="pair">
        <div>
          <h2 className="title" aria-label="效果如何？">
            <Letters text="效果如何？" />
          </h2>
          <p>
            {findings[i]}
          </p>
        </div>
        <div className="filter">
          <Choices
            name="选择对照试验"
            labels={["独立复现", "成对任务", "Qwen", "LFM"]}
            index={i}
            setIndex={choose}
          />
        </div>
      </div>
      <div className="plots pair" aria-live="polite" aria-atomic="true">
        {["含关键错误或无依据断言", "完整正确交付"].map((k, p) => {
          const [n, h0, h1, o0, o1] = results[i];
          const [a, b] = p ? [o0, o1] : [h0, h1];
          return (
            <div className="plot" key={k}>
              <h3>
                {k} <small>{p ? "越多越好" : "越少越好"}</small>
              </h3>
              {[a, b].map((m, j) => (
                <div className="bar" key={j}>
                  <span>{j ? "入口 T" : "原生"}</span>
                  <div>
                    <i style={{ "--v": m / n }} />
                  </div>
                  <Count key={i} value={m} total={n} />
                </div>
              ))}
            </div>
          );
        })}
      </div>
      <div className="footnote">
        <p>4.2 RC2 · 每题每组只答一次，未调用其他模型复核。结果仅适用于该组样本。</p>
        <a className="link" href="comparison.html">交互对照图 ↗</a>
        <Link to={i === 0 ? "docs/replication.md" : "docs/paired-delivery.md"}>实测报告与局限</Link>
      </div>
    </section>
  );
}
const hosts = [
  ["Codex", "codex"],
  ["Claude Code", "claude-code"],
  ["Cursor", "cursor"],
  ["Antigravity", "antigravity"],
  ["Copilot CLI", "github-copilot"],
  ["OpenCode", "opencode"],
];
function Hosts() {
  return (
    <section className="hosts" id="hosts">
      <div className="wrap">
        <h2 className="title" aria-label="接入你的工作环境">
          <Letters text="接入你的工作环境" />
        </h2>
        <p>六类宿主适配，按需启用。选择客户端查看配置与回退方法。</p>
      </div>
      <div className="host-links">
        {hosts.map(([label, slug]) => (
          <a
            key={slug}
            href={manual + "integrations/" + slug + "/README.md"}
            aria-label={label}
          >
            <span>
              <Letters text={label} />
            </span>
            <Icon type="out" size={24} />
          </a>
        ))}
      </div>
      <div className="wrap footnote">
        <p>
          四类 CLI 使用本机固定响应测试。Cursor 和 Antigravity 仅做事件回放。
        </p>
        <Link to="integrations/README.md">接入范围与限制</Link>
      </div>
    </section>
  );
}
function Install() {
  const [copy, setCopy] = useState("复制命令"),
    code = "python scripts/task_check.py schemas/action.json";
  const ref = useRef(),
    timer = useRef();
  useEffect(() => () => clearTimeout(timer.current), []);
  async function copyCode() {
    try {
      await navigator.clipboard.writeText(code);
      setCopy("已复制");
    } catch {
      const r = document.createRange();
      r.selectNodeContents(ref.current);
      const s = getSelection();
      s.removeAllRanges();
      s.addRange(r);
      setCopy("请手动复制");
    }
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopy("复制命令"), 2100);
  }
  return (
    <section className="install" id="install">
      <div className="rain" aria-hidden="true">
        {Array.from({ length: 30 }, (_, i) => (
          <i key={i} style={{ "--i": i }} />
        ))}
      </div>
      <div className="wrap pair">
        <div>
          <h2 className="title" aria-label="开始使用">
            <Letters text="开始使用" />
          </h2>
          <p>4.2.0-rc.2 预发布 · MIT 开源</p>
          <div className="actions">
            <CTA to={pkg} icon="download">
              下载入口 T
            </CTA>
            <Link to={release}>全部版本与校验值</Link>
          </div>
        </div>
        <div className="how">
          <h3>解压到技能目录</h3>
          <p>
            把整个 <code>source-first/</code>{" "}
            放进宿主支持的技能目录。先备份旧版，避免同时加载两份。
          </p>
          <h3>开启新会话</h3>
          <p>显式选用 source-first，试问 K17 示例。自动触发取决于宿主。</p>
          <h3>试跑离线检查</h3>
          <p>
            在技能目录使用 Python 3.8+
            运行以下命令。它只检查示例记录，不会执行部署。
          </p>
          <button className="copy" onClick={copyCode} title={copy}>
            <code ref={ref}>{code}</code>
            <span aria-live="polite">
              {copy}
              <Icon type={copy === "已复制" ? "check" : "copy"} size={16} />
            </span>
          </button>
          <Link to="docs/quickstart.md">安装与排查指南</Link>
        </div>
      </div>
    </section>
  );
}
function Footer() {
  return (
    <footer>
      <div className="wrap">
        <Brand />
        <nav aria-label="项目资源">
          <a href={manual + "README.en.md"}>English</a>
          <a href="assets/source-first-qr.png" download>
            下载二维码
          </a>
          <a href={manual + "LICENSE"}>MIT 许可</a>
          <a href={repo}>GitHub</a>
        </nav>
        <a className="back" href="#main" aria-label="返回顶部">
          <Icon type="up" />
        </a>
      </div>
    </footer>
  );
}
function App() {
  const [move, setMove] = useState(false),
    root = useRef();
  useEffect(() => {
    const pref = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => {
      let muted = false;
      try {
        muted = localStorage.getItem("sf-pause") === "yes";
      } catch {}
      setMove(!pref.matches && !muted);
    };
    sync();
    pref.addEventListener("change", sync);
    return () => pref.removeEventListener("change", sync);
  }, []);
  function toggle() {
    setMove(!move);
    try {
      localStorage.setItem("sf-pause", move ? "yes" : "no");
    } catch {}
  }
  useGSAP(
    () => {
      document.documentElement.classList.toggle("animated", move);
      if (!move) return;
      return choreograph(root.current);
    },
    { scope: root, dependencies: [move], revertOnUpdate: true },
  );
  return (
    <Motion.Provider value={move}>
      <div ref={root} className={move ? "motion" : "still"}>
        <a className="skip" href="#main">
          跳到正文
        </a>
        <Header toggle={toggle} />
        <main id="main">
          <Hero />
          <Principle />
          <Demo />
          <Scenarios />
          <Risk />
          <Results />
          <Hosts />
          <Install />
        </main>
        <Footer />
      </div>
    </Motion.Provider>
  );
}
if (client) hydrateRoot(document.querySelector("#root"), <App />);
export default App;
