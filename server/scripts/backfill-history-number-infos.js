require('dotenv').config({ path: require('node:path').resolve(__dirname, '..', '.env'), quiet: true });

const mysql = require('mysql2/promise');

const ZODIACS = ['鼠', '牛', '虎', '兔', '龙', '蛇', '马', '羊', '猴', '鸡', '狗', '猪'];

// Fixed standard wave colors for numbers 1..49 (invariant across all years).
const RED_NUMBERS = new Set([1, 2, 7, 8, 12, 13, 18, 19, 23, 24, 29, 30, 34, 35, 40, 45, 46]);
const BLUE_NUMBERS = new Set([3, 4, 9, 10, 14, 15, 20, 25, 26, 31, 36, 37, 41, 42, 47, 48]);
const GREEN_NUMBERS = new Set([5, 6, 11, 16, 17, 21, 22, 27, 28, 32, 33, 38, 39, 43, 44, 49]);

// Lunar New Year day-of-year switch boundaries (1-indexed daily draw No):
// before switchNo -> prevZodiac (at number 1), from switchNo onward -> yearZodiac (at number 1).
const YEAR_ZODIAC_SWITCH = {
  2023: { switchNo: 22, before: '虎', after: '兔' }, // 2023-01-22
  2024: { switchNo: 41, before: '兔', after: '龙' }, // 2024-02-10
  2025: { switchNo: 29, before: '龙', after: '蛇' }, // 2025-01-29
  2026: { switchNo: 48, before: '蛇', after: '马' }, // 2026-02-17
};

function colorForNumber(n) {
  if (RED_NUMBERS.has(n)) return '红';
  if (BLUE_NUMBERS.has(n)) return '蓝';
  if (GREEN_NUMBERS.has(n)) return '绿';
  throw new Error(`Invalid lottery ball number: ${n}`);
}

function zodiacForNumber(year, No, n) {
  const rule = YEAR_ZODIAC_SWITCH[year];
  if (!rule) throw new Error(`No zodiac boundary configured for year ${year}`);
  const baseZodiac = No < rule.switchNo ? rule.before : rule.after;
  const baseIdx = ZODIACS.indexOf(baseZodiac);
  return ZODIACS[(baseIdx + 12 - ((n - 1) % 12)) % 12];
}

function buildNumberInfos(row) {
  const nums = [row.n1, row.n2, row.n3, row.n4, row.n5, row.n6, row.n7];
  return nums.map((number) => ({
    number,
    color: colorForNumber(number),
    zodiac: zodiacForNumber(row.year, row.No, number),
  }));
}

async function main() {
  const apply = process.argv.includes('--apply');
  const overwrite = process.argv.includes('--overwrite');

  const conn = await mysql.createConnection({
    host: process.env.DB_HOST || 'localhost',
    port: Number(process.env.DB_PORT || 3306),
    user: process.env.DB_USER || 'root',
    password: process.env.DB_PASSWORD || '',
    database: process.env.DB_NAME || 'fe_prediction',
  });

  try {
    // 1. Self-check formula against all existing 2026 rows before touching anything.
    const [rows2026] = await conn.query(
      'SELECT id, year, `No`, n1, n2, n3, n4, n5, n6, n7, number_infos FROM history WHERE year = 2026 AND number_infos IS NOT NULL ORDER BY `No` ASC',
    );
    let colorMismatches = 0;
    let zodiacMismatches = 0;
    for (const r of rows2026) {
      const existing = typeof r.number_infos === 'string' ? JSON.parse(r.number_infos) : r.number_infos;
      const computed = buildNumberInfos(r);
      for (let i = 0; i < 7; i++) {
        if (existing[i].color !== computed[i].color) colorMismatches++;
        if (existing[i].zodiac !== computed[i].zodiac) zodiacMismatches++;
      }
    }
    console.log(
      `Formula self-check on ${rows2026.length} existing 2026 draws (${rows2026.length * 7} balls): colorMismatches=${colorMismatches}, zodiacMismatches=${zodiacMismatches}`,
    );
    if (colorMismatches > 0 || zodiacMismatches > 0) {
      throw new Error('Self-check failed against 2026 reference rows; aborting backfill.');
    }

    // 2. Load pre-2026 rows missing number_infos (or all pre-2026 if --overwrite).
    const whereSql = overwrite ? 'year < 2026' : 'year < 2026 AND number_infos IS NULL';
    const [targets] = await conn.query(
      `SELECT id, year, \`No\`, n1, n2, n3, n4, n5, n6, n7 FROM history WHERE ${whereSql} ORDER BY year ASC, \`No\` ASC`,
    );

    const byYear = {};
    for (const r of targets) byYear[r.year] = (byYear[r.year] || 0) + 1;
    console.log(`Target rows to backfill: ${targets.length}`, byYear);

    if (!apply) {
      console.log('Dry run only. Re-run with --apply to write to MySQL.');
      if (targets.length > 0) {
        console.log('Sample first:', targets[0].year + '-' + targets[0].No, JSON.stringify(buildNumberInfos(targets[0])));
        console.log('Sample last:', targets[targets.length - 1].year + '-' + targets[targets.length - 1].No, JSON.stringify(buildNumberInfos(targets[targets.length - 1])));
      }
      return;
    }

    await conn.beginTransaction();
    let updated = 0;
    for (const r of targets) {
      const infos = buildNumberInfos(r);
      await conn.query('UPDATE history SET number_infos = ? WHERE id = ?', [JSON.stringify(infos), r.id]);
      updated++;
    }
    await conn.commit();
    console.log(`Successfully backfilled number_infos for ${updated} rows.`);
  } catch (err) {
    await conn.rollback().catch(() => {});
    throw err;
  } finally {
    await conn.end();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
