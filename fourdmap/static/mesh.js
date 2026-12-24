/** Pattern mesh layer tree. Unknown layers stay ABSENT/HELD. Author: Aziel Eliab only. */
const tree = document.getElementById("pattern-mesh-tree");
if (tree) {
  fetch("/v1/mesh_layer_list", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: "{}",
  })
    .then((r) => r.json())
    .then((data) => {
      const layers = data.layers || (data.result && data.result.layers) || [];
      const byDomain = {};
      for (const layer of layers) {
        (byDomain[layer.domain] ||= []).push(layer);
      }
      tree.replaceChildren();
      for (const domain of Object.keys(byDomain)) {
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = domain;
        details.appendChild(summary);
        for (const layer of byDomain[domain]) {
          const label = document.createElement("label");
          label.className = "layer";
          const box = document.createElement("input");
          box.type = "checkbox";
          box.disabled = true;
          box.setAttribute("aria-label", `${layer.id} ${layer.label || ""} ${layer.status}`);
          const span = document.createElement("span");
          span.textContent = `${layer.id} ${layer.label || ""} `;
          const badge = document.createElement("span");
          badge.className = "epistemic-badge";
          badge.dataset.tag = layer.status || "ABSENT";
          badge.textContent = layer.status || "ABSENT";
          span.appendChild(badge);
          label.append(box, span);
          details.appendChild(label);
        }
        tree.appendChild(details);
      }
    })
    .catch(() => {
      tree.textContent = "Pattern mesh registry is unavailable offline until the local server answers.";
    });
}
