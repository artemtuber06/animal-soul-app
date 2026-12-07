import * as THREE from 'three';
import QRCode from 'qrcode';

const tg = window.Telegram?.WebApp;
if (tg) {
  tg.ready();
  tg.expand();
}

const tgUser = tg?.initDataUnsafe?.user;
if (tgUser?.first_name) {
  document.getElementById('user-name').textContent = tgUser.first_name;
}

const params = new URLSearchParams(window.location.search);
const rawStart = params.get('startapp') || tg?.initDataUnsafe?.start_param || '';
const cardId =
  params.get('card') ||
  (rawStart.startsWith('card_') ? rawStart.replace('card_', '') : 'AS-CRO-001-0001');

const BOT_USERNAME = 'YourAnimalSoulBot';
const APP_SHORT_NAME = 'soul';
const deepLink = `https://t.me/${BOT_USERNAME}/${APP_SHORT_NAME}?startapp=card_${cardId}`;

document.getElementById('card-id').textContent = `ID: ${cardId}`;
document.getElementById('card-link').textContent = deepLink;

QRCode.toCanvas(document.getElementById('qr-canvas'), deepLink, { width: 78, margin: 1 });

document.getElementById('copy-btn').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(deepLink);
    tg?.showPopup?.({ title: 'Скопійовано', message: 'Посилання на картку скопійовано!' });
  } catch {
    alert(deepLink);
  }
});

const canvas = document.getElementById('scene');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(45, window.innerWidth / window.innerHeight, 0.1, 100);
camera.position.z = 5.2;

scene.add(new THREE.AmbientLight(0xffffff, 1.1));
const keyLight = new THREE.DirectionalLight(0xffb347, 2.2);
keyLight.position.set(2.5, 3, 4);
scene.add(keyLight);

const rimLight = new THREE.DirectionalLight(0x5ec8ff, 1.2);
rimLight.position.set(-3, -2, 2);
scene.add(rimLight);

const cardGroup = new THREE.Group();
scene.add(cardGroup);

const texLoader = new THREE.TextureLoader();
const frontTex = texLoader.load('/card.jpg');
frontTex.colorSpace = THREE.SRGBColorSpace;

const bodyGeo = new THREE.BoxGeometry(2.4, 3.3, 0.12);
const frameMat = new THREE.MeshStandardMaterial({
  color: 0xff8c1a,
  metalness: 0.65,
  roughness: 0.28,
});
cardGroup.add(new THREE.Mesh(bodyGeo, frameMat));

const frontPlane = new THREE.Mesh(
  new THREE.PlaneGeometry(2.2, 3.08),
  new THREE.MeshStandardMaterial({ map: frontTex, roughness: 0.35 })
);
frontPlane.position.z = 0.065;
cardGroup.add(frontPlane);

const backCanvas = document.createElement('canvas');
backCanvas.width = 512;
backCanvas.height = 716;
const ctx = backCanvas.getContext('2d');
ctx.fillStyle = '#161124';
ctx.fillRect(0, 0, 512, 716);
ctx.strokeStyle = '#ff9d2e';
ctx.lineWidth = 10;
ctx.strokeRect(20, 20, 472, 676);
ctx.fillStyle = '#ffae42';
ctx.font = 'bold 34px sans-serif';
ctx.textAlign = 'center';
ctx.fillText('ANIMAL SOUL', 256, 130);
ctx.fillStyle = '#ffffff';
ctx.font = 'bold 28px monospace';
ctx.fillText(cardId, 256, 320);
ctx.fillStyle = '#b9b2cf';
ctx.font = '22px sans-serif';
ctx.fillText('EPIC SOUL • LEVEL 1', 256, 380);

const backTex = new THREE.CanvasTexture(backCanvas);
backTex.colorSpace = THREE.SRGBColorSpace;
const backPlane = new THREE.Mesh(
  new THREE.PlaneGeometry(2.2, 3.08),
  new THREE.MeshStandardMaterial({ map: backTex, roughness: 0.5 })
);
backPlane.rotation.y = Math.PI;
backPlane.position.z = -0.065;
cardGroup.add(backPlane);

let isDragging = false;
let prevX = 0;
let prevY = 0;
let targetRotY = 0;
let targetRotX = 0;

canvas.addEventListener('pointerdown', (e) => {
  isDragging = true;
  prevX = e.clientX;
  prevY = e.clientY;
});

window.addEventListener('pointerup', () => {
  isDragging = false;
});

window.addEventListener('pointermove', (e) => {
  if (!isDragging) return;
  const dx = e.clientX - prevX;
  const dy = e.clientY - prevY;
  prevX = e.clientX;
  prevY = e.clientY;
  targetRotY += dx * 0.01;
  targetRotX = Math.max(-0.6, Math.min(0.6, targetRotX + dy * 0.008));
});

document.getElementById('flip-btn').addEventListener('click', () => {
  targetRotY += Math.PI;
});

window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

function animate() {
  requestAnimationFrame(animate);
  if (!isDragging) {
    targetRotY += 0.003;
  }
  cardGroup.rotation.y += (targetRotY - cardGroup.rotation.y) * 0.1;
  cardGroup.rotation.x += (targetRotX - cardGroup.rotation.x) * 0.1;
  renderer.render(scene, camera);
}
animate();
