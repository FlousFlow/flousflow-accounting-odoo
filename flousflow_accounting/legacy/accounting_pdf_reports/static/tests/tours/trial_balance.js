import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("ff_trial_balance_controls", {
    steps: () => [
        { trigger: ".ff_trial_balance .ff_tb_search" },
        { trigger: ".ff_tb_dropdown:nth-of-type(1) button.dropdown-toggle", run: "click" },
        { trigger: ".ff_tb_menu .ff_tb_option" },
        { trigger: ".ff_tb_dropdown:nth-of-type(2) button.dropdown-toggle", run: "click" },
        { trigger: ".ff_tb_menu .dropdown-item", run() {
            const button = [...document.querySelectorAll(".ff_tb_menu .dropdown-item")]
                .find((item) => item.textContent.includes("Previous Period"));
            if (!button) throw new Error("Previous Period is missing.");
            button.click();
        } },
        { trigger: ".ff_tb_menu input[type='number']" },
        { trigger: ".ff_tb_menu .btn-primary", run: "click" },
        { trigger: ".ff_tb_table thead tr:first-child th:nth-child(4)" },
        { trigger: ".ff_trial_balance button .fa-file-excel-o" },
    ],
});
