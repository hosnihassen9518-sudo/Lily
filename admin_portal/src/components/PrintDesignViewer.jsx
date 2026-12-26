import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { STLLoader } from "three/addons/loaders/STLLoader.js";

function loadGeometry(data) {
  const view = new DataView(data);
  const count = view.byteLength >= 84 ? view.getUint32(80, true) : 0;
  if (count && view.byteLength === 84 + 50 * count) {
    if (count > 120_000) throw new Error("Too many triangles");
    return new STLLoader().parse(data);
  }
  const source = new TextDecoder().decode(data).trimStart();
  if (!/^solid[^\r\n]*[\r\n]/.test(source)) throw new Error("Invalid STL");
  // Strip names so STLLoader only sees the actual solid delimiters.
  const normalized = source.replace(/^[\t ]*(endsolid|solid)[^\r\n]*/gm, "$1");
  const triangles = normalized.match(/\bendfacet\b/g)?.length || 0;
  if (triangles === 0 || triangles > 120_000) throw new Error("Invalid STL triangle count");
  return new STLLoader().parse(normalized);
}

export default function PrintDesignViewer({ file }) {
  const stage = useRef(null);
  const view = useRef(null);
  const [status, setStatus] = useState("Loading 3D preview…");

  useEffect(() => {
    let active = true;
    const cleanup = [];
    const host = stage.current;
    setStatus("Loading 3D preview…");

    async function mount() {
      try {
        if (file.size > 8 * 1024 * 1024) throw new Error("STL exceeds the upload limit");
        const data = await file.arrayBuffer();
        if (!active) return;
        const geometry = loadGeometry(data);
        cleanup.push(() => geometry.dispose());
        geometry.rotateX(-Math.PI / 2);
        geometry.computeBoundingBox();
        const bounds = geometry.boundingBox;
        const size = bounds.getSize(new THREE.Vector3());
        const extent = Math.max(size.x, size.y, size.z);
        if (!Number.isFinite(extent) || extent <= 0) throw new Error("Empty STL");
        geometry.center();
        geometry.scale(2.4 / extent, 2.4 / extent, 2.4 / extent);
        geometry.computeVertexNormals();

        const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
        cleanup.push(() => renderer.dispose());
        renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        renderer.toneMapping = THREE.ACESFilmicToneMapping;
        host.append(renderer.domElement);
        cleanup.push(() => renderer.domElement.remove());
        const canvas = renderer.domElement;
        canvas.tabIndex = 0;
        canvas.setAttribute("aria-label", "Interactive 3D model. Use arrow keys to rotate.");

        const camera = new THREE.PerspectiveCamera(33, 1, 0.1, 60);
        const controls = new OrbitControls(camera, canvas);
        cleanup.push(() => controls.dispose());
        controls.enablePan = false;
        controls.minDistance = 1.8;
        controls.maxDistance = 16;
        const scene = new THREE.Scene();
        const material = new THREE.MeshStandardMaterial({ color: "#d9c3ac", side: THREE.DoubleSide });
        cleanup.push(() => material.dispose());
        scene.add(new THREE.Mesh(geometry, material));
        scene.add(new THREE.HemisphereLight("#ffffff", "#7d6b64", 2));
        const key = new THREE.DirectionalLight("#fff5ed", 2.5);
        key.position.set(3, 5, 4);
        scene.add(key);

        const render = () => renderer.render(scene, camera);
        controls.addEventListener("change", render);
        const resize = () => {
          camera.aspect = Math.max(host.clientWidth, 1) / Math.max(host.clientHeight, 1);
          camera.updateProjectionMatrix();
          renderer.setSize(host.clientWidth, host.clientHeight, false);
          render();
        };
        const observer = new ResizeObserver(resize);
        observer.observe(host);
        cleanup.push(() => observer.disconnect());

        // Match the storefront's orbit buttons and keyboard controls.
        function orbit(yaw, pitch = 0) {
          const offset = camera.position.clone().sub(controls.target);
          const spherical = new THREE.Spherical().setFromVector3(offset);
          spherical.theta += yaw;
          spherical.phi += pitch;
          spherical.makeSafe();
          camera.position.copy(controls.target).add(offset.setFromSpherical(spherical));
          controls.update();
        }
        function reset() {
          camera.position.set(2.6, 2, 5.3);
          controls.update();
        }
        const directions = {
          ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
        };
        canvas.addEventListener("keydown", (event) => {
          const direction = directions[event.key];
          if (!direction) return;
          event.preventDefault();
          orbit(direction[0] * Math.PI / 12, direction[1] * Math.PI / 12);
        });
        const zoom = (factor) => {
          camera.position.multiplyScalar(factor);
          controls.update();
        };
        reset();
        resize();
        view.current = { orbit, reset, zoom };
        setStatus("");
      } catch {
        if (active) {
          cleanup.splice(0).reverse().forEach((dispose) => dispose());
          setStatus("3D preview is unavailable. Check the STL file and browser WebGL support.");
        }
      }
    }

    mount();
    return () => {
      active = false;
      view.current = null;
      cleanup.reverse().forEach((dispose) => dispose());
    };
  }, [file]);

  return (
    <div>
      <div className="print-design-stage">
        <div className="print-design-canvas" ref={stage} />
        {status && <p role="status">{status}</p>}
      </div>
      {!status && <div className="access-actions print-design-controls">
        <button type="button" className="secondary-button" onClick={() => view.current?.orbit(-Math.PI / 6)}>Rotate left</button>
        <button type="button" className="secondary-button" onClick={() => view.current?.orbit(Math.PI / 6)}>Rotate right</button>
        <button type="button" className="secondary-button" onClick={() => view.current?.zoom(0.8)}>Zoom in</button>
        <button type="button" className="secondary-button" onClick={() => view.current?.zoom(1.25)}>Zoom out</button>
        <button type="button" className="secondary-button" onClick={() => view.current?.reset()}>Reset view</button>
      </div>}
    </div>
  );
}
