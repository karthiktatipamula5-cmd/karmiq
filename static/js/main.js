// Small interactive enhancements for the KARMIQ MVP
document.addEventListener('DOMContentLoaded', () => {
    const navbar = document.getElementById('mainNavbar');
    const navCollapse = document.getElementById('navbarNav');

    // Add a subtle shadow to the sticky navbar when scrolling
    if (navbar) {
        const updateNavbarShadow = () => {
            navbar.classList.toggle('scrolled', window.scrollY > 12);
        };
        updateNavbarShadow();
        window.addEventListener('scroll', updateNavbarShadow, { passive: true });
    }

    // Close mobile menu after tapping a navigation link
    if (navCollapse && window.bootstrap) {
        const links = navCollapse.querySelectorAll('a.nav-link, a.btn');
        links.forEach((link) => {
            link.addEventListener('click', () => {
                if (navCollapse.classList.contains('show')) {
                    const collapse = window.bootstrap.Collapse.getOrCreateInstance(navCollapse);
                    collapse.hide();
                }
            });
        });
    }
});
