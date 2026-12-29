import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
let entered = false;
export function choreograph(root) {
  const $ = gsap.utils.selector(root);
  const initial = window.scrollY < 35 && !entered;
  entered = true;
  if (initial) {
    gsap
      .timeline({ defaults: { ease: "power4.out" } })
      .from(".glyph", {
        yPercent: 42,
        rotationX: -58,
        opacity: 0.08,
        stagger: 0.075,
        duration: 0.94,
        transformOrigin: "50% 94%",
        clearProps: "transform,opacity",
      })
      .from(
        "h1 sup",
        { y: 21, scale: 0.45, opacity: 0, duration: 0.64, ease: "back.out(2)" },
        0.38,
      )
      .from(
        ".intro,.hero-actions,.hero-floor",
        { y: 20, opacity: 0, duration: 0.85, stagger: 0.09 },
        0.27,
      )
      .from(
        ".sculpture",
        { scale: 0.92, rotation: -5, opacity: 0.18, duration: 1.32 },
        0,
      )
      .from(
        ".top > *",
        { y: -8, opacity: 0.1, duration: 0.65, stagger: 0.06 },
        0.05,
      );
  }
  const scrub = (trigger, start = "top bottom", end = "bottom top") => ({
    trigger,
    start,
    end,
    scrub: 0.54,
    invalidateOnRefresh: true,
  });
  gsap.to(".reading", {
    scaleX: 1,
    ease: "none",
    scrollTrigger: { start: 0, end: "max", scrub: 0.16 },
  });
  gsap.to(".hero-body", {
    yPercent: -18,
    opacity: 0.15,
    ease: "none",
    scrollTrigger: scrub(".hero", "20% top", "88% top"),
  });
  gsap.to(".hero-floor", {
    opacity: 0,
    ease: "none",
    scrollTrigger: scrub(".hero", "top top", "24% top"),
  });
  gsap
    .timeline({ scrollTrigger: scrub(".principle", "top 93%", "64% 46%") })
    .from(".principle h2", { opacity: 0.15, y: 68, duration: 0.65 })
    .from(".principle em", { color: "#131725", duration: 0.3 }, 0.42)
    .from(
      ".principle path",
      { strokeDashoffset: 1, duration: 0.45, ease: "power2.out" },
      0.58,
    )
    .from(".principle p", { opacity: 0, y: 15, duration: 0.4 }, 0.72);
  gsap.to(".knot i", {
    rotation: (i) => i * 9 + 110,
    scaleX: (i) => 1 - i * 0.014,
    stagger: 0.012,
    ease: "none",
    scrollTrigger: scrub(".principle"),
  });
  gsap.from(".demo", {
    clipPath: "inset(0 6% round 44px)",
    scrollTrigger: scrub(".demo", "top 96%", "top 38%"),
    ease: "none",
  });
  gsap.from(".rain i", {
    yPercent: 114,
    rotation: 11,
    stagger: 0.024,
    ease: "power2.out",
    scrollTrigger: scrub(".install", "top bottom", "bottom 96%"),
  });
  for (const [container, selector] of [
    [".demo", ".prompt > *, .readout"],
    [".scenarios", ".side,.case"],
    [".risk", ".steps button,.level-copy"],
    [".results", ".pair:first-child > *,.plot,.footnote"],
    [".hosts", ".title,.hosts p,.host-links a"],
    [".install", ".title,.install .actions,.how > *"],
  ]) {
    const el = $(container)[0];
    gsap.from(el.querySelectorAll(selector), {
      y: 33,
      opacity: 0,
      duration: 0.81,
      ease: "power3.out",
      stagger: 0.062,
      clearProps: "opacity,transform",
      scrollTrigger: { trigger: el, start: "top 94%", once: true },
    });
  }
  gsap.from(".bar i", {
    scaleX: 0,
    stagger: 0.075,
    duration: 1.1,
    ease: "power3.out",
    scrollTrigger: { trigger: ".plots", start: "top 90%", once: true },
  });
  gsap.to(".fan", {
    rotation: 48,
    yPercent: -9,
    ease: "none",
    scrollTrigger: scrub(".scenarios"),
  });
  gsap.from(".host-links", {
    xPercent: -5,
    ease: "none",
    scrollTrigger: scrub(".hosts", "top bottom", "center center"),
  });
  const ctx = gsap.context(() => {
    const links = $(".top nav a");
    links.forEach((link) => {
      const target = root.querySelector(link.hash);
      ScrollTrigger.create({
        trigger: target,
        start: "top 35%",
        end: "bottom 35%",
        toggleClass: { targets: link, className: "active" },
      });
    });
  }, root);
  for (const el of $(".title")) {
    gsap.from(el.querySelectorAll(".letter"), {
      opacity: 0,
      yPercent: 70,
      rotation: 9,
      rotationX: -64,
      transformOrigin: "0 100%",
      duration: 0.86,
      ease: "expo.out",
      stagger: 0.057,
      clearProps: "opacity,transform",
      scrollTrigger: { trigger: el, start: "top 94%", once: true },
    });
  }
  gsap.from(".fan i", {
    rotation: -76,
    scale: 0.44,
    ease: "expo.out",
    duration: 1.15,
    stagger: 0.039,
    clearProps: "transform",
    scrollTrigger: { trigger: ".fan", start: "top 91%", once: true },
  });
  gsap.from(".track button", {
    x: 50,
    stagger: 0.115,
    duration: 0.8,
    ease: "power3.out",
    scrollTrigger: { trigger: ".track", start: "top 93%", once: true },
  });
  gsap.from(".steps button", {
    rotationX: -68,
    transformOrigin: "50% 100%",
    duration: 1.12,
    stagger: 0.064,
    ease: "expo.out",
    scrollTrigger: { trigger: ".steps", start: "top 86%", once: true },
  });
  // Keep perpetual CSS loops near the viewport. Scroll-linked tweens remain reversible.
  const loops = $(".hero,.demo,.principle,.risk,.install");
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries)
        entry.target.classList.toggle("idle", !entry.isIntersecting);
    },
    { rootMargin: "100px 0px" },
  );
  loops.forEach((section) => observer.observe(section));
  let timer;
  const refresh = () => {
    clearTimeout(timer);
    timer = setTimeout(() => ScrollTrigger.refresh(), 135);
  };
  const resize = new ResizeObserver(refresh);
  resize.observe(root);
  return () => {
    clearTimeout(timer);
    resize.disconnect();
    observer.disconnect();
    loops.forEach((section) => section.classList.remove("idle"));
    ctx.revert();
    $(".top nav a").forEach((a) => a.classList.remove("active"));
  };
}
