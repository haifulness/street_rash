// Render the shop-sign atlas for the old-quarter track: 4 x 16 cells of 512 x 128 px, each a
// fictional shop sign (generic trade words, house numbers, no phone numbers or real businesses).
// Cell k sits at column k % 4, row floor(k / 4) from the top. The track generator maps sign quads
// to cells and treats signs whose `food` flag is set as eateries (stools and tables outside).
// Usage: node assets/scripts/make-sign-atlas.mjs
import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';

const repo = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const OUT = join(repo, 'assets', 'build', 'textures');

const COLS = 4;
const ROWS = 16;
const W = 512;
const H = 128;

// [title, subtitle, food]
const SHOPS = [
  ['PHỞ BÒ', 'Gia truyền', true],
  ['TẠP HÓA', 'Bánh kẹo - Nước ngọt', false],
  ['SỬA XE MÁY', 'Vá săm - Thay dầu', false],
  ['CƠM TẤM', 'Sườn bì chả', true],
  ['BÁNH MÌ', 'Pa tê - Chả lụa', true],
  ['CÀ PHÊ', 'Giải khát', true],
  ['VÀNG BẠC', 'Đá quý', false],
  ['NHÀ THUỐC', 'Tân dược', false],
  ['ĐIỆN THOẠI', 'Sửa chữa - Phụ kiện', false],
  ['BÚN CHẢ', 'Nem rán', true],
  ['GẠO', 'Nước mắm - Dầu ăn', false],
  ['MAY ĐO', 'Âu phục - Áo dài', false],
  ['KHÓA', 'Đánh chìa khóa', false],
  ['NHÀ NGHỈ', 'Phòng sạch', false],
  ['CẮT TÓC', 'Gội đầu', false],
  ['BIA HƠI', 'Đồ nhắm', true],
  ['VẢI SỢI', 'Chăn ga gối', false],
  ['ĐỒ GỖ', 'Bàn ghế - Tủ', false],
  ['TRÀ ĐÁ', 'Hướng dương', true],
  ['HẢI SẢN', 'Tươi sống', true],
  ['XE ĐẠP', 'Mua bán - Sửa chữa', false],
  ['SƠN NƯỚC', 'Vật liệu xây dựng', false],
  ['IN ẤN', 'Photo - Quảng cáo', false],
  ['KÍNH MẮT', 'Đo mắt', false],
  ['GIÀY DÉP', 'Túi xách', false],
  ['ĐIỆN GIA DỤNG', 'Quạt - Nồi cơm', false],
  ['CHÈ', 'Kem - Sữa chua', true],
  ['XÔI', 'Bánh chưng', true],
  ['LẨU', 'Nướng', true],
  ['BÚN BÒ', 'Huế', true],
  ['MIẾN LƯƠN', 'Cháo', true],
  ['NƯỚC MÍA', 'Sinh tố', true],
];
const COLORS = [
  ['#b3121a', '#ffe14d'],
  ['#0e3f8c', '#ffffff'],
  ['#f2c230', '#8a1010'],
  ['#1d6b34', '#fff6d6'],
  ['#f4f0e6', '#b3121a'],
  ['#7a1f6b', '#ffffff'],
  ['#e05a10', '#ffffff'],
  ['#202020', '#f2c230'],
];

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');

function cell(k) {
  const [title, sub] = SHOPS[k % SHOPS.length];
  const [bg, fg] = COLORS[(k * 5 + Math.floor(k / SHOPS.length)) % COLORS.length];
  const number = `Số ${((k * 37) % 180) + 2}`;
  const x = (k % COLS) * W;
  const y = Math.floor(k / COLS) * H;
  const size = title.length > 10 ? 54 : 64;
  return `<g transform="translate(${x},${y})">
    <rect width="${W}" height="${H}" fill="${bg}"/>
    <rect x="6" y="6" width="${W - 12}" height="${H - 12}" fill="none" stroke="${fg}" stroke-width="3" opacity="0.8"/>
    <text x="${W / 2}" y="70" font-family="Arial, Helvetica, sans-serif" font-weight="bold" font-size="${size}" fill="${fg}" text-anchor="middle">${esc(title)}</text>
    <text x="${W / 2}" y="108" font-family="Arial, Helvetica, sans-serif" font-size="26" fill="${fg}" text-anchor="middle">${esc(sub)} · ${number}</text>
  </g>`;
}

const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${COLS * W}" height="${ROWS * H}">
${Array.from({ length: COLS * ROWS }, (_, k) => cell(k)).join('\n')}
</svg>`;

await mkdir(OUT, { recursive: true });
await sharp(Buffer.from(svg)).png().toFile(join(OUT, 'signs.png'));
const food = Array.from({ length: COLS * ROWS }, (_, k) => SHOPS[k % SHOPS.length][2]);
await writeFile(
  join(OUT, 'signs.json'),
  `${JSON.stringify({ cols: COLS, rows: ROWS, food }, null, 2)}\n`,
);
console.log(`signs.png: ${COLS * ROWS} cells`);
