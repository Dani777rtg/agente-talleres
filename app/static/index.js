fetch("/api/workshops").then(r => r.json()).then(items => {
  for (const w of items) {
    const a = document.createElement("a");
    a.className = "card";
    a.href = "/t/" + w.slug;
    const img = document.createElement("img");
    img.src = `/static/logos/${w.slug}.svg`;
    img.alt = "";
    a.append(img, document.createTextNode(w.name));
    document.getElementById("list").append(a);
  }
});
