/* =========================================================================
   globe.js — Three.js animated globe (fixed background).
   - Wireframe earth + point cloud + glowing atmosphere
   - Slow auto-rotation, subtle parallax on mouse move
   - window.FuelGlobe.drawArc(startLatLon, finishLatLon) draws a great-circle
     arc between two [lat, lon] points (called after a successful search).
   Pure Three.js r128, no external controls. Degrades gracefully if WebGL absent.
   ========================================================================= */
(function () {
  "use strict";

  const canvas = document.getElementById("globe-canvas");
  if (!canvas || typeof THREE === "undefined") return;

  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: true,
    });
  } catch (e) {
    return; // no WebGL — CSS gradient background stays
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
  camera.position.set(0, 0, 7.2);

  const RADIUS = 2.4;
  const root = new THREE.Group();
  scene.add(root);
  root.rotation.z = 0.32; // tilt like an axis

  // --- wireframe sphere -----------------------------------------------------
  const wire = new THREE.Mesh(
    new THREE.SphereGeometry(RADIUS, 36, 28),
    new THREE.MeshBasicMaterial({
      color: 0x1f6f78,
      wireframe: true,
      transparent: true,
      opacity: 0.22,
    }),
  );
  root.add(wire);

  // --- inner solid (dark, gives depth) -------------------------------------
  root.add(
    new THREE.Mesh(
      new THREE.SphereGeometry(RADIUS * 0.985, 36, 28),
      new THREE.MeshBasicMaterial({ color: 0x081320 }),
    ),
  );

  // --- point cloud "landmass speckle" on the surface -----------------------
  const N = 1400;
  const pts = new Float32Array(N * 3);
  for (let i = 0; i < N; i++) {
    const u = Math.random(),
      v = Math.random();
    const theta = 2 * Math.PI * u,
      phi = Math.acos(2 * v - 1);
    const r = RADIUS * 1.002;
    pts[i * 3] = r * Math.sin(phi) * Math.cos(theta);
    pts[i * 3 + 1] = r * Math.cos(phi);
    pts[i * 3 + 2] = r * Math.sin(phi) * Math.sin(theta);
  }
  const cloudGeo = new THREE.BufferGeometry();
  cloudGeo.setAttribute("position", new THREE.BufferAttribute(pts, 3));
  root.add(
    new THREE.Points(
      cloudGeo,
      new THREE.PointsMaterial({
        color: 0x34e0d0,
        size: 0.028,
        transparent: true,
        opacity: 0.85,
      }),
    ),
  );

  // --- atmosphere glow (slightly larger, additive) -------------------------
  root.add(
    new THREE.Mesh(
      new THREE.SphereGeometry(RADIUS * 1.14, 36, 28),
      new THREE.MeshBasicMaterial({
        color: 0x34e0d0,
        transparent: true,
        opacity: 0.05,
        side: THREE.BackSide,
      }),
    ),
  );

  // --- far starfield --------------------------------------------------------
  const SN = 600;
  const stars = new Float32Array(SN * 3);
  for (let i = 0; i < SN; i++) {
    stars[i * 3] = (Math.random() - 0.5) * 60;
    stars[i * 3 + 1] = (Math.random() - 0.5) * 60;
    stars[i * 3 + 2] = (Math.random() - 0.5) * 60 - 12;
  }
  const starGeo = new THREE.BufferGeometry();
  starGeo.setAttribute("position", new THREE.BufferAttribute(stars, 3));
  scene.add(
    new THREE.Points(
      starGeo,
      new THREE.PointsMaterial({
        color: 0x5b6c8f,
        size: 0.06,
        transparent: true,
        opacity: 0.6,
      }),
    ),
  );

  // --- arc layer (cleared/redrawn per search) ------------------------------
  const arcGroup = new THREE.Group();
  root.add(arcGroup);

  function latLonToVec(lat, lon, r) {
    const phi = (90 - lat) * (Math.PI / 180);
    const theta = (lon + 180) * (Math.PI / 180);
    return new THREE.Vector3(
      -r * Math.sin(phi) * Math.cos(theta),
      r * Math.cos(phi),
      r * Math.sin(phi) * Math.sin(theta),
    );
  }

  function drawArc(startLatLon, finishLatLon) {
    while (arcGroup.children.length) arcGroup.remove(arcGroup.children[0]);

    const a = latLonToVec(startLatLon[0], startLatLon[1], RADIUS * 1.01);
    const b = latLonToVec(finishLatLon[0], finishLatLon[1], RADIUS * 1.01);
    const mid = a
      .clone()
      .add(b)
      .multiplyScalar(0.5)
      .normalize()
      .multiplyScalar(RADIUS * (1.0 + a.distanceTo(b) * 0.16));
    const curve = new THREE.QuadraticBezierCurve3(a, mid, b);
    const geo = new THREE.BufferGeometry().setFromPoints(curve.getPoints(60));
    arcGroup.add(
      new THREE.Line(
        geo,
        new THREE.LineBasicMaterial({
          color: 0xffb648,
          transparent: true,
          opacity: 0.95,
        }),
      ),
    );

    [a, b].forEach((p, i) => {
      const dot = new THREE.Mesh(
        new THREE.SphereGeometry(0.05, 12, 12),
        new THREE.MeshBasicMaterial({ color: i === 0 ? 0x34e0d0 : 0xff5d8f }),
      );
      dot.position.copy(p);
      arcGroup.add(dot);
    });

    // rotate globe so the arc faces the camera
    const target = a.clone().add(b).multiplyScalar(0.5).normalize();
    const targetLon = Math.atan2(target.z, -target.x);
    root.userData.spinTo = -targetLon - Math.PI / 2;
  }

  window.FuelGlobe = {
    drawArc,
    setTheme(theme) {
      const light = theme === "light";
      wire.material.color.set(light ? 0x0e9a8c : 0x1f6f78);
      wire.material.opacity = light ? 0.28 : 0.22;
      // inner sphere is the 2nd child added to root; recolor for the theme
      const inner = root.children[1];
      if (inner && inner.material)
        inner.material.color.set(light ? 0xeef3fb : 0x081320);
    },
  };

  // --- interaction: subtle parallax ----------------------------------------
  let targetX = 0,
    targetY = 0;
  window.addEventListener("mousemove", (e) => {
    targetX = (e.clientX / window.innerWidth - 0.5) * 0.4;
    targetY = (e.clientY / window.innerHeight - 0.5) * 0.3;
  });

  // --- resize ---------------------------------------------------------------
  function resize() {
    const w = window.innerWidth,
      h = window.innerHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  window.addEventListener("resize", resize);
  resize();

  // --- animation loop -------------------------------------------------------
  function tick() {
    root.rotation.y += 0.0016;
    if (root.userData.spinTo !== undefined) {
      // ease toward the requested longitude
      const diff =
        ((root.userData.spinTo - root.rotation.y + Math.PI) % (2 * Math.PI)) -
        Math.PI;
      root.rotation.y += diff * 0.04;
    }
    camera.position.x += (targetX * 2 - camera.position.x) * 0.04;
    camera.position.y += (-targetY * 2 - camera.position.y) * 0.04;
    camera.lookAt(0, 0, 0);
    renderer.render(scene, camera);
    requestAnimationFrame(tick);
  }
  tick();
})();
