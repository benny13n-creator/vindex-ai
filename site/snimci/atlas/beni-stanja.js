(() => {
  "use strict";
  if (!("IntersectionObserver" in window) || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const cards = document.querySelectorAll(".atlas-beni-poses > li");
  const observer = new IntersectionObserver((entries) => {
    entries.forEach(({ isIntersecting, target }) => {
      if (!isIntersecting) return;
      target.classList.add("is-benijev-pokret");
      observer.unobserve(target);
    });
  }, { threshold: 0.42 });
  cards.forEach((card) => observer.observe(card));
})();
