const navToggle = document.querySelector("[data-nav-toggle]");
const siteNav = document.querySelector("[data-nav]");

if (navToggle && siteNav) {
    navToggle.addEventListener("click", () => {
        const isOpen = siteNav.classList.toggle("is-open");
        navToggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
        const label = navToggle.querySelector(".sr-only");
        if (label) {
            label.textContent = isOpen ? "Close menu" : "Open menu";
        }
    });

    siteNav.querySelectorAll("a").forEach((link) => {
        link.addEventListener("click", () => {
            siteNav.classList.remove("is-open");
            navToggle.setAttribute("aria-expanded", "false");
            const label = navToggle.querySelector(".sr-only");
            if (label) {
                label.textContent = "Open menu";
            }
        });
    });
}
