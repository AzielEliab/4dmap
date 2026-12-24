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
      const domainLabels = {};
      for (const row of data.domains || (data.result && data.result.domains) || []) {
        domainLabels[row.id] = row.label || row.id;
      }
      const byDomain = {};
      for (const layer of layers) {
        (byDomain[layer.domain] ||= []).push(layer);
      }
      const statusLabel = (status) => {
        const key = String(status || "ABSENT");
        return ({ ABSENT: "Absent", HELD: "Held", AVAILABLE: "Available", PARTIAL: "Partial" })[key] || key;
      };
      tree.replaceChildren();
      for (const domain of Object.keys(byDomain)) {
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = domainLabels[domain] || domain;
        summary.title = domain;
        details.appendChild(summary);
        for (const layer of byDomain[domain]) {
          const label = document.createElement("label");
          label.className = "layer";
          label.title = layer.id;
          const box = document.createElement("input");
          box.type = "checkbox";
          box.disabled = true;
          box.dataset.layerId = layer.id;
          box.setAttribute("aria-label", `${layer.label || layer.id} ${statusLabel(layer.status)}`);
          const span = document.createElement("span");
          span.textContent = `${layer.label || layer.id} `;
          const badge = document.createElement("span");
          badge.className = "epistemic-badge";
          badge.dataset.tag = layer.status || "ABSENT";
          badge.textContent = statusLabel(layer.status);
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
