const LONG_MERCHANT = '浙江博学好少年教育科技发展有限公司长名称测试样本'
const LONG_SCHOOL = '余姚市东风教育集团实验小学附属分校高年级校区'

const months = Array.from({ length: 12 }, (_, i) => `2026-${String(i + 1).padStart(2, '0')}`)
const dailyDates = Array.from({ length: 30 }, (_, i) => `2026-11-${String(i + 1).padStart(2, '0')}`)
const grades = [
  '小班', '中班', '大班', '一年级', '二年级', '三年级', '四年级', '五年级',
  '六年级', '七年级', '八年级', '九年级', '高一', '高二', '高三'
]

export const MOCK_ADMIN_USER = {
  id: 1,
  username: 'ci_admin',
  name: '超级管理员',
  display: '超级管理员',
  is_superadmin: true,
  role: 'admin',
  role_label: '超级管理员',
  status: 1,
  pages: [
    'dashboard', 'business', 'annual', 'product', 'own_magazines', 'user', 'region', 'channel',
    'subscription', 'pay', 'school', 'targets', 'silent_merchants', 'screen', 'platform', 'users',
    'tax', 'detail', 'finance', 'reconciliation'
  ]
}

export const MENU_CATALOG = [
  { key: 'dashboard', label: '运营概览', group: 'analytics', group_label: '数据分析' },
  { key: 'business', label: '经营分析', group: 'analytics', group_label: '数据分析' },
  { key: 'annual', label: '年度对比', group: 'analytics', group_label: '数据分析' },
  { key: 'product', label: '商品分析', group: 'analytics', group_label: '数据分析' },
  { key: 'own_magazines', label: '自研杂志', group: 'analytics', group_label: '数据分析' },
  { key: 'user', label: '订阅用户', group: 'analytics', group_label: '数据分析' },
  { key: 'region', label: '区域分析', group: 'analytics', group_label: '数据分析' },
  { key: 'channel', label: '渠道与退款', group: 'analytics', group_label: '数据分析' },
  { key: 'subscription', label: '期满续订', group: 'analytics', group_label: '数据分析' },
  { key: 'pay', label: '支付转化', group: 'analytics', group_label: '数据分析' },
  { key: 'school', label: '学校分析', group: 'analytics', group_label: '数据分析' },
  { key: 'targets', label: '目标与预警', group: 'analytics', group_label: '数据分析' },
  { key: 'silent_merchants', label: '沉默商户', group: 'analytics', group_label: '数据分析' },
  { key: 'screen', label: '监控大屏', group: 'analytics', group_label: '数据分析' },
  { key: 'platform', label: '运维与审计', group: 'ops', group_label: '平台运维' },
  { key: 'users', label: '账号与权限', group: 'ops', group_label: '平台运维' },
  { key: 'tax', label: '税局报送', group: 'reports', group_label: '报表与导出' },
  { key: 'detail', label: '商户明细对账', group: 'reports', group_label: '报表与导出' },
  { key: 'finance', label: '财务对账导出', group: 'reports', group_label: '报表与导出' },
  { key: 'reconciliation', label: '资金对账中心', group: 'reports', group_label: '报表与导出' }
]

const MENU_PRESETS = [
  {
    key: 'ops',
    label: '运营预设',
    pages: [
      'dashboard', 'business', 'annual', 'product', 'own_magazines', 'user', 'region', 'channel',
      'subscription', 'pay', 'school', 'targets', 'silent_merchants', 'screen', 'platform'
    ]
  },
  { key: 'finance', label: '财务预设', pages: ['tax', 'detail', 'finance', 'reconciliation'] },
  { key: 'readonly', label: '管理层看板', pages: ['dashboard', 'business', 'annual', 'screen'] }
]

const sampleTrend = dailyDates.map((d, i) => ({
  label: d,
  date: d,
  orders: 400 + (i % 7) * 55,
  users: 350 + (i % 7) * 40,
  new_users: 40 + (i % 5) * 12,
  gmv: 52000 + (i % 7) * 6800,
  refund_amount: 120 + (i % 4) * 35,
  refund_rate: Number((0.18 + (i % 4) * 0.05).toFixed(2)),
  orders_total: 420 + (i % 7) * 55,
  orders_paid: 400 + (i % 7) * 55,
  orders_unpaid: 20 + (i % 3) * 6,
  conv_rate: Number((93.5 + (i % 4) * 1.1).toFixed(2))
}))

const sampleHourly = Array.from({ length: 24 }, (_, h) => ({
  hour: String(h).padStart(2, '0'),
  orders: 30 + ((h * 17) % 120)
}))

const sampleChannels = [
  { channel: 'abc', name: '农行渠道', orders: 12500, share_orders: 62.5, gmv: 1850000, share_gmv: 64.2, aov: 148, orders_total: 13200, orders_paid: 12500, orders_unpaid: 700, conv_rate: 94.7, gmv_paid: 1850000 },
  { channel: 'llpay', name: '连连渠道', orders: 7500, share_orders: 37.5, gmv: 1030000, share_gmv: 35.8, aov: 137.33, orders_total: 8000, orders_paid: 7500, orders_unpaid: 500, conv_rate: 93.75, gmv_paid: 1030000 }
]

const sampleMerchants = Array.from({ length: 10 }, (_, i) => ({
  rank: i + 1,
  merchant_no: `M2026000${i + 1}`,
  name: i === 0 ? LONG_MERCHANT : `示例出版社有限公司_${i + 1}`,
  channel_label: i % 2 === 0 ? '农行' : '连连',
  orders: 1200 - i * 80,
  gmv: 280000 - i * 19000
}))

const sampleSchools = Array.from({ length: 20 }, (_, i) => ({
  rank: i + 1,
  school_id: 100 + i,
  school_name: i === 0 ? LONG_SCHOOL : `示例实验学校_${i + 1}`,
  province_name: '浙江省',
  city_name: '杭州市',
  region_name: '西湖区',
  orders: 1800 - i * 60,
  gmv: 320000 - i * 11000,
  share_gmv: Number((8.5 - i * 0.3).toFixed(2)),
  refund_rate: 0.25,
  expired_users: 400 - i * 10,
  renewed_users: 160 - i * 5,
  renewal_rate: Number((40 - i * 0.5).toFixed(2))
}))

const sampleSilentRows = Array.from({ length: 20 }, (_, i) => ({
  merchant_no: `SM2026${String(i + 1).padStart(3, '0')}`,
  name: i % 3 === 0 ? LONG_MERCHANT : `沉默测试商户_${i + 1}`,
  channel: i % 2 === 0 ? 'abc' : 'llpay',
  channel_label: i % 2 === 0 ? '农行' : '连连',
  last_order_date: '2026-08-15',
  silent_days: 45 + i * 5,
  level: i < 6 ? 'warn' : (i < 12 ? 'high' : 'danger'),
  level_label: i < 6 ? '提醒' : (i < 12 ? '重点关注' : '高风险'),
  orders90: 0,
  gmv90: 0,
  orders_all: 650 - i * 8,
  gmv_all: 98000 - i * 1200
}))

export function buildApiMock(pathname, method = 'GET', body = null) {
  if (pathname === '/api/health') return { ok: true, time: '2026-12-25T10:00:00' }
  if (pathname === '/api/auth/me') return { ok: true, user: MOCK_ADMIN_USER }
  if (pathname === '/api/auth/logout') return { ok: true }
  if (pathname === '/api/auth/change-password' && method === 'POST') {
    return { ok: true, token: 'ci-mock-token', user: MOCK_ADMIN_USER }
  }
  if (pathname === '/api/users') {
    return {
      ok: true,
      items: [
        {
          id: 1,
          username: 'ci_admin',
          display_name: '超级管理员',
          is_superadmin: true,
          status: 1,
          menu_permissions: MOCK_ADMIN_USER.pages,
          remark: '系统内置巡检超管',
          last_login_at: '2026-12-25 09:30:00',
          created_by: 'cli',
          updated_by: 'cli',
          created_at: '2026-01-01 00:00:00',
          updated_at: '2026-12-25 09:30:00'
        },
        {
          id: 2,
          username: 'ops_user',
          display_name: '运营专员',
          is_superadmin: false,
          status: 1,
          menu_permissions: MENU_PRESETS[0].pages,
          remark: '运营部',
          last_login_at: '2026-12-24 18:10:00',
          created_by: 'ci_admin',
          updated_by: 'ci_admin',
          created_at: '2026-06-01 10:00:00',
          updated_at: '2026-12-24 18:10:00'
        }
      ],
      total: 2,
      page: 1,
      page_size: 20,
      summary: { total: 2, active: 2, disabled: 0, superadmin: 1, active_superadmin: 1 },
      menu_catalog: MENU_CATALOG,
      menu_presets: MENU_PRESETS
    }
  }
  if (pathname === '/api/periods') {
    return {
      periods: [
        { label: '2026年 11月 (11-01 ~ 11-30)', start: '2026-11-01 00:00:00', end: '2026-11-30 23:59:59', default: true },
        { label: '自定义时间范围', start: null, end: null }
      ]
    }
  }
  if (pathname === '/api/config') {
    return {
      finance_merchants: [
        { merchant_name: '杭州贝乐文化传播有限公司', abc_id: '1', llpay_id: '2' },
        { merchant_name: LONG_MERCHANT, abc_id: '', llpay_id: '3' }
      ],
      merged_subdir: '双渠道合并对账单',
      can_open_dir: false
    }
  }
  if (pathname === '/api/merchants') {
    return {
      ok: true,
      count: 2,
      counts: { abc: 1, llpay: 1, both: 1, total: 2 },
      merchants: [`${LONG_MERCHANT}（农行+连连）`, '杭州经纬图书有限公司（农行）'],
      mapping: {},
      items: []
    }
  }
  if (pathname === '/api/task/status') {
    return { running: false, status_text: '系统就绪', progress: 0, indeterminate: true, success: null, logs: [], log_count: 0 }
  }
  if (pathname === '/api/files') {
    return {
      ok: true,
      exists: true,
      files: [
        { name: '双渠道明细对账-浙江博学好少年教育科技发展有限公司长名称测试.xlsx', rel_path: 'a.xlsx', size: 142310, mtime: '2026-12-25 09:00:00', category: 'detail' }
      ],
      packages: [
        { name: '商户明细对账_20261225-090000_超长任务归档文件名称测试.zip', rel_path: '_packages/detail/p.zip', size: 3829100, mtime: '2026-12-25 09:00:00', file_count: 74, module: 'detail', module_label: '商户明细对账' }
      ]
    }
  }
  if (pathname === '/api/stats/overview') {
    return {
      ok: true,
      data: {
        updated_at: '2026-12-25 09:30:00',
        today: { active_users: 1230, orders: 1480, gmv: 215000 },
        month: { active_users: 18500, orders: 22400, gmv: 3420000 },
        total: { orders: 520000, gmv: 78200000, users: 198000, merchants: 189, merchants_abc: 141, merchants_llpay: 87 },
        refund: { orders: 920, amount: 124500 }
      }
    }
  }
  if (pathname === '/api/stats/trend') return { ok: true, data: sampleTrend }
  if (pathname === '/api/stats/channels') return { ok: true, data: sampleChannels }
  if (pathname === '/api/stats/top-merchants') return { ok: true, data: sampleMerchants }
  if (pathname === '/api/stats/hourly') return { ok: true, data: sampleHourly }
  if (pathname === '/api/stats/merchants') return { ok: true, data: { rows: sampleMerchants, total: 10, page: 1, page_size: 20 } }
  if (pathname === '/api/stats/silent-merchants') {
    return {
      ok: true,
      data: {
        summary: { total: 65, warn: 20, high: 22, danger: 23, max_days: 245 },
        rows: sampleSilentRows,
        total: 65,
        page: 1,
        page_size: 20
      }
    }
  }
  if (pathname === '/api/analytics/business') {
    return {
      ok: true,
      data: {
        period: { days: 180, start: '2026-06-29', end: '2026-12-25' },
        summary: { orders: 26500, gmv: 3920000, users: 18900, avg_order_value: 147.92, orders_per_user: 1.4, refund_rate: 0.21 },
        prev_summary: { orders: 24424, gmv: 3496878, users: 17797, avg_order_value: 143.47, orders_per_user: 1.38, refund_rate: 0.26 },
        compare: { orders: 8.5, gmv: 12.1, users: 6.2, avg_order_value: 3.1, orders_per_user: 1.4, refund_rate: -0.05 },
        trend_daily: sampleTrend,
        monthly_heatmap: months.map((_, i) => ({ y: 2026, m: i + 1, orders: 12000 + i * 1100, gmv: 1800000 + i * 150000 })),
        quarterly: [{ y: 2026, q: 1, orders: 32000 }, { y: 2026, q: 2, orders: 41000 }, { y: 2026, q: 3, orders: 28000 }, { y: 2026, q: 4, orders: 49000 }],
        semester: [{ semester: '2025秋', orders: 56000 }, { semester: '2026春', orders: 62000 }, { semester: '2026秋', orders: 68000 }],
        weekday: ['周一', '周二', '周三', '周四', '周五', '周六', '周日'].map((l, i) => ({ label: l, orders: 3200 + i * 240 })),
        hourly: sampleHourly,
        data_as_of: '2026-12-24',
        updated_at: '2026-12-25 09:30:00'
      }
    }
  }
  if (pathname === '/api/analytics/annual') {
    return {
      ok: true,
      data: {
        data_start: '2024-01-01',
        as_of: '2026-12-25',
        ytd: { year: 2026, orders: 180000, gmv: 26500000, avg_order_value: 147.22, yoy: { orders: 11.2, gmv: 14.5, avg_order_value: 2.9 } },
        latest_month: { year: 2026, month: 11, gmv: 3420000, gmv_mom: 8.4, gmv_yoy: 15.2 },
        years: [
          { year: 2024, complete: true, period: '2024-01-01 ~ 2024-12-31', orders: 142000, gmv: 19800000, avg_order_value: 139.44, refund_rate: 0.28, yoy: {}, yoy_label: '基期年份无同比口径说明', note: '全年完整结算且包含历史迁移数据记录' },
          { year: 2025, complete: true, period: '2025-01-01 ~ 2025-12-31', orders: 161800, gmv: 23140000, avg_order_value: 143.02, refund_rate: 0.22, yoy: { orders: 13.9, gmv: 16.9 }, yoy_label: '2025全年对比2024全年有效交易口径', note: '含寒暑假跨期顺延结算订单说明备注文本' },
          { year: 2026, complete: false, period: '2026-01-01 ~ 2026-12-25', orders: 180000, gmv: 26500000, avg_order_value: 147.22, refund_rate: 0.19, yoy: { orders: 11.2, gmv: 14.5 }, yoy_label: '截至今日同比去年同期一致周期', note: '未完结年度持续按日增量刷新' }
        ],
        monthly: [2025, 2026].map(y => ({
          year: y,
          months: Array.from({ length: 12 }, (_, i) => ({ m: i + 1, orders: 12000 + i * 500, gmv: 1800000 + i * 90000, orders_yoy: 8.2, gmv_yoy: 10.5, gmv_mom: 3.1 }))
        }))
      }
    }
  }
  if (pathname === '/api/analytics/product') {
    return {
      ok: true,
      data: {
        period: { days: 90, start: '2026-09-26', end: '2026-12-25' },
        packs: Array.from({ length: 10 }, (_, i) => ({ item_pack_id: 1000 + i, title: `畅销套餐组合第${i + 1}期`, orders: 3200 - i * 210, gmv: 468000 - i * 31000 })),
        magazines: Array.from({ length: 10 }, (_, i) => ({ name: `少儿期刊系列_${i + 1}`, quantity: 5800 - i * 380 })),
        publishers: Array.from({ length: 10 }, (_, i) => ({ press: `示例少年出版社_${i + 1}`, quantity: 8200 - i * 540 })),
        total_publishers: 42,
        refund_top: Array.from({ length: 8 }, (_, i) => ({ name: `退款样本刊物_${i + 1}`, refund_amount: 12800 - i * 900 })),
        grades: grades.map((g, i) => ({ grade_name: g, orders: 2200 - i * 90 })),
        data_as_of: '2026-12-24',
        updated_at: '2026-12-25 09:30:00'
      }
    }
  }
  if (pathname === '/api/analytics/product/rank') {
    return {
      ok: true,
      data: {
        rows: Array.from({ length: 10 }, (_, i) => ({
          rank: i + 1,
          name: `畅销套餐组合第${i + 1}期`,
          orders: 3200 - i * 210,
          gmv: 468000 - i * 31000
        })),
        total: 10,
        page: 1,
        page_size: 20
      }
    }
  }
  if (pathname === '/api/analytics/own-magazines') {
    return {
      ok: true,
      data: {
        range: { start: '2026-09-26', end: '2026-12-25' },
        total: { quantity: 48200, orders: 29400, gmv: 2310000, group_count: 8, name_count: 132 },
        items: Array.from({ length: 8 }, (_, i) => ({ key: `g${i}`, label: `自研系列${i + 1}`, quantity: 8000 - i * 700, gmv: 380000 - i * 30000, order_share: 12.5, gmv_share: 12.5, names: ['期号A'] })),
        trend: sampleTrend.map(x => ({ date: x.date, quantity: x.orders, orders: x.orders, gmv: x.gmv })),
        breakdown: [],
        data_as_of: '2026-12-25',
        note: '统计口径说明'
      }
    }
  }
  if (pathname === '/api/analytics/user') {
    return {
      ok: true,
      data: {
        period: { days: 90, start: '2026-09-26', end: '2026-12-25' },
        summary: {
          total_users: 198000,
          period_users: 42000,
          new_users: 16800,
          old_users: 25200,
          repeat_users: 13200,
          repurchase_rate: 31.4,
          orders: 63840,
          gmv: 9352560,
          orders_per_user: 1.52,
          avg_order_value: 146.5
        },
        compare: { period_users: 7.2, new_users: 9.1, old_users: 5.8, repurchase_rate: 1.4, avg_order_value: 2.3 },
        new_user_trend: sampleTrend,
        retention: Array.from({ length: 8 }, (_, i) => ({
          week_start: `2026-11-${String(2 + i * 7).padStart(2, '0')}`,
          week_users: 3200 + i * 80,
          retained_users: i === 7 ? 0 : 960 + i * 30,
          retention_rate: i === 7 ? null : Number((30.0 + i * 0.4).toFixed(2))
        })),
        semester_retention: ['2024春', '2024秋', '2025春', '2025秋', '2026春', '2026秋', '2027春'].map((s, i) => ({
          semester: s, prev_semester: '上学期', ongoing: i === 6, prev_users: 28000, cur_users: 31000, retained_users: 12400 + i * 300, other_users: 18600, retention_rate: 44.2 + i
        })),
        data_as_of: '2026-12-24',
        updated_at: '2026-12-25 09:30:00'
      }
    }
  }
  if (pathname === '/api/analytics/user/frequency') {
    return {
      ok: true,
      data: {
        scope: 'period',
        period: { days: 90, start: '2026-09-26', end: '2026-12-25' },
        total_users: 198000,
        active_users: 42000,
        repeat_users: 13200,
        repeat_rate: 31.43,
        total_orders: 67950,
        total_gmv: 9954675,
        buckets: [
          { sort_order: 1, bucket: '1次', users: 28800, share_users: 68.57, orders: 28800, share_orders: 42.38, gmv: 4219200, share_gmv: 42.38, avg_gmv_per_user: 146.5 },
          { sort_order: 2, bucket: '2次', users: 7200, share_users: 17.14, orders: 14400, share_orders: 21.19, gmv: 2109600, share_gmv: 21.19, avg_gmv_per_user: 293.0 },
          { sort_order: 3, bucket: '3次', users: 3100, share_users: 7.38, orders: 9300, share_orders: 13.69, gmv: 1362450, share_gmv: 13.69, avg_gmv_per_user: 439.5 },
          { sort_order: 4, bucket: '4次', users: 1400, share_users: 3.33, orders: 5600, share_orders: 8.24, gmv: 820400, share_gmv: 8.24, avg_gmv_per_user: 586.0 },
          { sort_order: 5, bucket: '5次', users: 700, share_users: 1.67, orders: 3500, share_orders: 5.15, gmv: 512750, share_gmv: 5.15, avg_gmv_per_user: 732.5 },
          { sort_order: 6, bucket: '6-10次', users: 650, share_users: 1.55, orders: 4550, share_orders: 6.7, gmv: 666575, share_gmv: 6.7, avg_gmv_per_user: 1025.5 },
          { sort_order: 7, bucket: '10次以上', users: 150, share_users: 0.36, orders: 1800, share_orders: 2.65, gmv: 263700, share_gmv: 2.65, avg_gmv_per_user: 1758.0 }
        ],
        updated_at: '2026-12-25 02:05:00',
        source: 'snapshot'
      }
    }
  }
  if (pathname === '/api/analytics/rfm') {
    return {
      ok: true,
      data: {
        days: 365,
        users: 42000,
        total_gmv: 9800000,
        thresholds: { recency_days: [30, 90, 180], freq: [1, 2, 4], amount: [145, 290, 580] },
        segments: ['重要价值客户', '一般价值客户', '重要保持客户', '重要发展客户', '一般保持客户'].map((seg, i) => ({
          segment: seg, users: 8000 - i * 800, share_users: 20, gmv: 2000000 - i * 180000, share_gmv: 20, avg_amount: 240 - i * 15
        })),
        updated_at: '2026-12-25 02:05:00',
        source: 'snapshot'
      }
    }
  }
  if (pathname === '/api/analytics/region') {
    const provinces = Array.from({ length: 15 }, (_, i) => ({
      province_id: i + 1,
      province_name: ['浙江省', '江苏省', '广东省', '山东省', '四川省', '河南省', '湖北省', '福建省', '安徽省', '湖南省', '河北省', '陕西省', '辽宁省', '江西省', '重庆市'][i],
      orders: 9000 - i * 420,
      gmv: 1450000 - i * 68000
    }))
    return {
      ok: true,
      data: {
        province_count: 15,
        provinces,
        top_cities: Array.from({ length: 15 }, (_, i) => ({ city_name: `城市_${i + 1}`, province_name: '浙江省', gmv: 420000 - i * 21000, orders: 2400 - i * 120 }))
      }
    }
  }
  if (pathname === '/api/analytics/region/cities') {
    return { ok: true, data: [{ city_name: '杭州市', gmv: 420000, orders: 2400 }, { city_name: '宁波市', gmv: 310000, orders: 1850 }] }
  }
  if (pathname === '/api/analytics/region/rank') {
    const names = ['浙江省', '江苏省', '广东省', '山东省', '四川省', '河南省', '湖北省', '福建省', '安徽省', '湖南省']
    return {
      ok: true,
      data: {
        rows: names.map((pname, i) => ({
          rank: i + 1,
          province_id: i + 1,
          province_name: pname,
          orders: 9000 - i * 420,
          gmv: 1450000 - i * 68000,
          share: Number((18.5 - i * 1.1).toFixed(1))
        })),
        total: names.length,
        page: 1,
        page_size: 20
      }
    }
  }
  if (pathname === '/api/analytics/channel') {
    return { ok: true, data: { channels: sampleChannels, refund_summary: { orders: 20000, refund_orders: 45, refund_amount: 6420, refund_rate: 0.23 }, refund_trend: sampleTrend } }
  }
  if (pathname === '/api/analytics/screen') {
    return {
      ok: true,
      data: {
        overview: { today: { active_users: 1230, orders: 1480, gmv: 215000 }, month: { gmv: 3420000 }, total: { gmv: 78200000 } },
        trend: sampleTrend,
        channels: sampleChannels,
        heatmap: months.map((_, i) => ({ y: 2026, m: i + 1, orders: 12000 + i * 1100, gmv: 1800000 + i * 150000 })),
        hourly: sampleHourly,
        top_merchants: sampleMerchants.slice(0, 6),
        top_packs: Array.from({ length: 6 }, (_, i) => ({ title: `大屏热门套餐_${i + 1}`, orders: 3200 - i * 320 })),
        provinces: ['浙江省', '江苏省', '广东省', '山东省', '四川省', '河南省', '湖北省', '福建省'].map((pname, i) => ({
          province_id: i + 1,
          province_name: pname,
          orders: 9000 - i * 420,
          gmv: 1450000 - i * 68000,
          share: Number((18.5 - i * 1.1).toFixed(1))
        })),
        updated_at: '2026-12-25 09:30:00'
      }
    }
  }
  if (pathname === '/api/analytics/subscription') {
    return {
      ok: true,
      data: {
        window_days: 90,
        summary: { expired_users: 18400, renewed_users: 7120, renewal_rate: 38.7, mature_renewal_rate: 42.1, mature_month_count: 9, immature_month_count: 3 },
        monthly: months.map((m, i) => ({ month: m, term: i < 7 ? '春' : '秋', mature: i < 9, expired_users: 1500 + i * 60, renewed_users: 600 + i * 25, renewal_rate: 40 })),
        timing: ['提前30天', '到期7天内', '到期后7天', '到期后30天', '到期后90天'].map((l, i) => ({ label: l, users: 1800 - i * 220, share: 20 })),
        by_grade: grades.map((g, i) => ({ grade_name: g, expired_users: 1200 - i * 40, renewed_users: 480 - i * 16, renewal_rate: 40 })),
        by_school: sampleSchools.slice(0, 15)
      }
    }
  }
  if (pathname === '/api/analytics/unrenewed') {
    return {
      ok: true,
      data: {
        month: '2026-09',
        mature: true,
        window_days: 90,
        limit: 200,
        count: 5,
        rows: Array.from({ length: 5 }, (_, i) => ({
          uid: 9000 + i, school_id: 100 + i, school_name: i === 0 ? LONG_SCHOOL : `续订学校_${i}`, province_name: '浙江省', city_name: '杭州市', grade_name: '三年级', expire_end: '2026-09-30', mobile: `138****000${i}`
        }))
      }
    }
  }
  if (pathname === '/api/analytics/subscription/schools') {
    return { ok: true, data: { rows: sampleSchools, total: sampleSchools.length, page: 1, page_size: 20 } }
  }
  if (pathname === '/api/analytics/unrenewed/page') {
    const rows = Array.from({ length: 5 }, (_, i) => ({
      uid: 9000 + i,
      school_id: 100 + i,
      school_name: i === 0 ? LONG_SCHOOL : `续订学校_${i}`,
      province_name: '浙江省',
      city_name: '杭州市',
      grade_name: '三年级',
      expire_end: '2026-09-30',
      mobile: `138****000${i}`
    }))
    return { ok: true, data: { month: '2026-09', rows, total: rows.length, page: 1, page_size: 20 } }
  }
  if (pathname === '/api/analytics/pay') {
    return {
      ok: true,
      data: {
        period: { days: 90, start: '2026-09-26', end: '2026-12-25' },
        summary: { orders_total: 21200, orders_paid: 20000, orders_unpaid: 1200, conv_rate: 94.34, gmv_paid: 2880000, avg_pay_minutes: 2.3 },
        trend: sampleTrend,
        channels: sampleChannels,
        data_as_of: '2026-12-24',
        updated_at: '2026-12-25 09:30:00'
      }
    }
  }
  if (pathname === '/api/analytics/unpaid') {
    const rows = Array.from({ length: 6 }, (_, i) => ({
      created_at: '2026-12-25 08:30:00',
      order_no: `ORD2026122500000000000${i}`,
      amount: 158,
      channel: i % 2 === 0 ? '农行' : '连连',
      school_name: i === 0 ? LONG_SCHOOL : `学校_${i + 1}`,
      grade_name: '五年级',
      pack_title: '2026秋季全学科订阅超长套餐标题示例',
      mobile: `139****100${i}`
    }))
    return {
      ok: true,
      data: {
        limit: 30,
        count: rows.length,
        rows
      }
    }
  }
  if (pathname === '/api/analytics/unpaid/page') {
    const rows = Array.from({ length: 6 }, (_, i) => ({
      order_no: `ORD2026122500000000000${i}`,
      created_at: '2026-12-25 08:30:00',
      amount: 158,
      channel: i % 2 === 0 ? '农行' : '连连',
      school_name: i === 0 ? LONG_SCHOOL : `学校_${i + 1}`,
      grade_name: '五年级',
      pack_title: '2026秋季全学科订阅超长套餐标题示例',
      mobile: `139****100${i}`
    }))
    return { ok: true, data: { rows, total: rows.length, page: 1, page_size: 20 } }
  }
  if (pathname === '/api/analytics/school') {
    return {
      ok: true,
      data: {
        summary: { schools_with_orders: 2730, coverage_rate: 41.24, total_schools: 6620, orders: 265167, gmv: 35739000, avg_gmv_per_school: 13091, refund_rate: 0.16, refund_orders: 427 },
        schools: sampleSchools
      }
    }
  }
  if (pathname === '/api/analytics/schools') {
    return { ok: true, data: { rows: sampleSchools, total: sampleSchools.length, page: 1, page_size: 20 } }
  }
  if (pathname === '/api/analytics/school/detail') {
    return {
      ok: true,
      data: {
        school: sampleSchools[0],
        summary: { orders: 1800, gmv: 320000, accounts: 1450, aov: 177.78, refund_orders: 4, refund_rate: 0.22 },
        trend: sampleTrend,
        grades: grades.slice(0, 6).map((g, i) => ({ grade_name: g, orders: 300 - i * 20, gmv: 52000, accounts: 260 }))
      }
    }
  }
  if (pathname === '/api/targets') {
    const targetData = {
      month: '2026-12',
      time_progress: 80.6,
      elapsed_days: 25,
      days_in_month: 31,
      orders: { key: 'orders', label: '月度订单数', has_target: true, actual: 22400, target: 28000, completion: 80.0, gap: 5600, projected: 27776, updated_by: 'admin', updated_at: '2026-12-01' },
      gmv: { key: 'gmv', label: '月度 GMV', has_target: true, actual: 3420000, target: 4000000, completion: 85.5, gap: 580000, projected: 4240800, updated_by: 'admin', updated_at: '2026-12-01' }
    }
    if (method === 'POST') return { ok: true, data: targetData }
    return { ok: true, data: targetData }
  }
  if (pathname === '/api/analytics/alerts') {
    return {
      ok: true,
      data: {
        alerts: [
          { level: 'danger', title: 'GMV 波动超过阈值', detail: '近 7 天日均 GMV 下降 18%', category: 'GMV 波动', link: '/business' },
          { level: 'warn', title: '支付转化率下降', detail: '昨日转化率 89.2%', category: '支付转化', link: '/pay' },
          { level: 'warn', title: '退款率偏高', detail: '连连渠道近 7 天退款率上升', category: '退款异常', link: '/channel' },
          { level: 'danger', title: '高风险沉默商户增加', detail: '新增 5 家超 90 天无单商户', category: '沉默商户', link: '/silent_merchants' },
          { level: 'info', title: '续订率略低于预期', detail: '当前批次续订率 34.1%', category: '续订率', link: '/subscription' }
        ],
        generated_at: '2026-12-25 09:30:00'
      }
    }
  }
  if (pathname === '/api/analytics/forecast') {
    return {
      ok: true,
      data: {
        method: '季节性同比外推',
        yoy_orders_pct: 12.4,
        yoy_gmv_pct: 14.8,
        history: months.map((m, i) => ({ month: m, orders: 12000 + i * 600, gmv: 1800000 + i * 95000 })),
        forecast: ['2027-01', '2027-02', '2027-03'].map((m, i) => ({
          month: m,
          orders: 15000 + i * 900,
          gmv: 2250000 + i * 140000,
          base_month: `2026-0${i + 1}`,
          base_orders: 12000 + i * 600,
          basis: '同比外推'
        })),
        generated_at: '2026-12-25 09:30:00'
      }
    }
  }
  if (pathname === '/api/dq/latest') {
    return {
      ok: true,
      data: {
        check_date: '2026-12-24',
        checked: 1,
        passed: 1,
        all_ok: true,
        checks: [{ check_name: '订单总量对账', wide_value: 1480, live_value: 1480, diff_value: 0, ok: true, checked_at: '2026-12-25 02:05:00' }]
      }
    }
  }
  if (pathname === '/api/dq/run' && method === 'POST') {
    return {
      ok: true,
      data: {
        check_date: '2026-12-24',
        checked: 1,
        passed: 1,
        checks: [{ check_name: '订单总量对账', wide_value: 1480, live_value: 1480, diff_value: 0, ok: true }]
      }
    }
  }
  if (pathname === '/api/reports/list') {
    return { ok: true, reports: [{ file: 'qrzd_weekly_report_20261221_长文件名校验.xlsx', kind: 'weekly', size: 245760, mtime: '2026-12-21 08:00:00' }] }
  }
  if (pathname === '/api/reports/generate' && method === 'POST') {
    return {
      ok: true,
      data: {
        kind: 'weekly',
        file: '经营周报_20261224.xlsx',
        size: 245760,
        start: '2026-12-18',
        end: '2026-12-24',
        generated_at: '2026-12-25 09:35:00'
      }
    }
  }
  if (pathname === '/api/scheduler/status') {
    return {
      ok: true,
      data: {
        started: false,
        started_at: '2026-12-25 00:00:00',
        mode: 'web(no-scheduler)',
        jobs: [{ id: 'daily_refresh', next_run_time: '2026-12-26 02:00:00' }],
        last_daily: { ok: true, time: '2026-12-25 02:00:12', duration: 18, persisted_at: '2026-12-25 02:00:13' },
        last_today: { ok: true, time: '2026-12-25 09:30:05', duration: 4, persisted_at: '2026-12-25 09:30:06' },
        last_repair: { ok: true, time: '2026-12-25 03:00:08', duration: 12, persisted_at: '2026-12-25 03:00:09' },
        last_weekly_report: { ok: true, time: '2026-12-21 08:00:22', persisted_at: '2026-12-21 08:00:23' },
        last_monthly_report: { ok: true, time: '2026-12-01 08:00:35', persisted_at: '2026-12-01 08:00:36' },
        last_report: { ok: true, time: '2026-12-21 08:00:22', persisted_at: '2026-12-21 08:00:23' }
      }
    }
  }
  if (pathname === '/api/audit/recent') {
    return {
      ok: true,
      logs: [{ id: 1, created_at: '2026-12-25 09:00:00', username: 'ci_admin', role: 'admin', method: 'POST', path: '/api/ops/followups', query: 'entity_type=silent_merchant&entity_key=SM2026001', status_code: 200, ip: '127.0.0.1' }]
    }
  }
  if (pathname === '/api/audit/page') {
    return {
      ok: true,
      data: {
        rows: [{ id: 1, created_at: '2026-12-25 09:00:00', username: 'ci_admin', role: 'admin', method: 'POST', path: '/api/ops/followups', query: 'entity_type=silent_merchant&entity_key=SM2026001', status_code: 200, ip: '127.0.0.1' }],
        total: 1,
        page: 1,
        page_size: 20
      }
    }
  }
  if (pathname === '/api/ops/followups') {
    if (method === 'POST') {
      const reqBody = typeof body === 'string'
        ? (() => { try { return JSON.parse(body) } catch (_) { return {} } })()
        : (body && typeof body === 'object' ? body : {})
      return {
        ok: true,
        data: {
          entity_type: reqBody.entity_type || 'silent_merchant',
          entity_key: reqBody.entity_key || 'SM2026001',
          entity_name: reqBody.entity_name || LONG_MERCHANT,
          status: reqBody.status || 'following',
          from_status: 'pending',
          assignee: reqBody.assignee ?? '超级管理员',
          note: reqBody.note ?? '',
          updated_by: 'ci_admin',
          updated_at: '2026-12-25 09:30:00'
        }
      }
    }
    return { ok: true, data: {} }
  }
  if (pathname === '/api/auth/login' && method === 'POST') {
    return { ok: true, token: 'ci-mock-token', expires_in: 43200, exp: Math.floor(Date.now() / 1000) + 43200, user: MOCK_ADMIN_USER }
  }
  if (pathname === '/api/auth/refresh' && method === 'POST') {
    return { ok: true, token: 'ci-mock-token', expires_in: 43200, exp: Math.floor(Date.now() / 1000) + 43200, user: MOCK_ADMIN_USER }
  }
  if (/^\/api\/users\/\d+$/.test(pathname) && method === 'PUT') {
    const reqBody = typeof body === 'string'
      ? (() => { try { return JSON.parse(body) } catch (_) { return {} } })()
      : (body && typeof body === 'object' ? body : {})
    return { ok: true, user: { ...MOCK_ADMIN_USER, ...reqBody } }
  }
  if (/^\/api\/users\/\d+\/reset-password$/.test(pathname) && method === 'POST') {
    return { ok: true }
  }
  if (/^\/api\/users\/\d+$/.test(pathname) && method === 'DELETE') {
    return { ok: true }
  }
  if (pathname === '/api/task/clear-logs' && method === 'POST') {
    return { ok: true }
  }
  if (pathname === '/api/task/tax' && method === 'POST') {
    return { ok: true, task: 'tax' }
  }
  if (pathname === '/api/task/detail' && method === 'POST') {
    return { ok: true, task: 'detail' }
  }
  if (pathname === '/api/task/finance' && method === 'POST') {
    return { ok: true, task: 'finance' }
  }
  if (pathname === '/api/ops/followups/history') {
    return {
      ok: true,
      data: [
        {
          id: 1,
          entity_type: 'silent_merchant',
          entity_key: 'SM2026001',
          from_status: 'pending',
          to_status: 'following',
          assignee: '超级管理员',
          note: '已联系商户确认恢复计划',
          operator: 'ci_admin',
          created_at: '2026-12-25 09:30:00'
        }
      ]
    }
  }
  const reconItems = [
    {
      group_id: 101,
      group_name: LONG_MERCHANT,
      channel: 'abc',
      channel_label: '农行新版',
      order_count: 1840,
      gross_gmv: 320000,
      refund_total: 4200,
      platform_fee: 3158,
      net_receivable: 312642,
      guaranteed_receivable: 298000,
      paid_amount: 240000,
      applied_paid_amount: 240000,
      frozen_amount: 18000,
      available_balance: 54642,
      pending_count: 1,
      paid_count: 6,
      reply_diff: 0,
      llpay_fee_total: 0,
      diff_amount: 0,
      diff_reason: '',
      payout_rate: 76.76,
      status: 'pending',
      status_label: '提款在途'
    },
    {
      group_id: 102,
      group_name: '杭州经纬图书有限公司',
      channel: 'llpay',
      channel_label: '连连支付',
      order_count: 960,
      gross_gmv: 180000,
      refund_total: 1500,
      platform_fee: 1785,
      net_receivable: 176715,
      guaranteed_receivable: 176715,
      paid_amount: 176715,
      applied_paid_amount: 176715,
      frozen_amount: 0,
      available_balance: 0,
      pending_count: 0,
      paid_count: 4,
      reply_diff: 0,
      llpay_fee_total: 120.5,
      diff_amount: 0,
      diff_reason: '',
      payout_rate: 100,
      status: 'balanced',
      status_label: '账实平账'
    },
    {
      group_id: 103,
      group_name: '浙江示范教材发行中心',
      channel: 'llpay',
      channel_label: '连连支付',
      order_count: 610,
      gross_gmv: 95000,
      refund_total: 5200,
      platform_fee: 898,
      net_receivable: 88902,
      guaranteed_receivable: 84000,
      paid_amount: 90200,
      applied_paid_amount: 90100,
      frozen_amount: 0,
      available_balance: -1298,
      pending_count: 0,
      paid_count: 3,
      reply_diff: 100,
      llpay_fee_total: 68,
      diff_amount: -1298,
      diff_reason: '账面余额为负（¥-1298.00），可能存在超提或提款后退款',
      payout_rate: 101.35,
      status: 'diff',
      status_label: '差异预警'
    }
  ]
  const reconWithdrawals = [
    {
      id: 9001,
      source_key: 'abc-9001',
      withdraw_no: 'WDABC202612250001',
      created_at: '2026-12-25 14:12:00',
      updated_at: '2026-12-25 14:12:00',
      group_id: 101,
      group_name: LONG_MERCHANT,
      channel: 'abc',
      channel_label: '农行新版',
      merchant_no: '1039919240AEHCM',
      account_mask: '3301 **** **** 8899',
      account_name: LONG_MERCHANT,
      bank_name: '中国农业银行',
      draw_money: 18000,
      actual_amount: 18000,
      reply_diff: 0,
      fee_amount: 0,
      is_transfer: 0,
      order_no: '',
      raw_status: 7,
      raw_status_label: '提款复核中',
      status: 'processing',
      status_label: '在途冻结',
      reason: ''
    },
    {
      id: 9002,
      source_key: 'llpay-9002',
      withdraw_no: 'WDLL202612200002',
      created_at: '2026-12-20 10:05:00',
      updated_at: '2026-12-20 11:20:00',
      group_id: 103,
      group_name: '浙江示范教材发行中心',
      channel: 'llpay',
      channel_label: '连连支付',
      merchant_no: 'weixiao_8',
      account_mask: '6222 **** **** 1024',
      account_name: '浙江示范教材发行中心',
      bank_name: '中国工商银行',
      draw_money: 90100,
      actual_amount: 90200,
      reply_diff: 100,
      fee_amount: 68,
      is_transfer: 1,
      order_no: 'LLTXN202612200099',
      raw_status: 3,
      raw_status_label: '已提款',
      status: 'paid',
      status_label: '已打款',
      reason: ''
    }
  ]
  if (pathname === '/api/reconciliation/overview') {
    return {
      ok: true,
      data: {
        as_of: '2026-12-30 11:00:00',
        scope_label: '全量累计（分账口径：农行新版 + 连连）',
        filters: { channel: 'all', status: 'all', q: '', sort_by: 'available_balance', sort_dir: 'desc', trend_months: 6 },
        kpi: {
          total_receivable: 578259,
          total_guaranteed: 558715,
          total_orders: 3410,
          total_paid: 506815,
          payout_rate: 87.65,
          total_available: 53444,
          groups_with_balance: 1,
          orgs_with_balance: 1,
          total_frozen: 18000,
          frozen_count: 1,
          diff_group_count: 1,
          diff_total_amount: 1198
        },
        legacy_abc: {
          order_count: 1760962,
          gross_gmv: 214569750.48,
          refund_total: 342366.6,
          platform_fee: 2142278.48,
          net_receivable: 212085105.4
        },
        platform_fee_summary: {
          receivable_fee: 5841,
          paid_amount: 4200,
          frozen_amount: 500,
          paid_count: 2,
          pending_count: 1
        },
        charts: {
          top_structure: reconItems.map(r => ({
            group_id: r.group_id,
            group_name: r.group_name,
            channel: r.channel,
            channel_label: r.channel_label,
            label: `${r.group_name} (${r.channel === 'abc' ? '农行' : '连连'})`,
            paid_amount: r.paid_amount,
            available_balance: Math.max(0, r.available_balance),
            frozen_amount: r.frozen_amount
          })),
          monthly_trend: ['2026-07', '2026-08', '2026-09', '2026-10', '2026-11', '2026-12'].map((ym, i) => ({
            month: ym,
            net_receivable: 65000 + i * 12000,
            paid_amount: 58000 + i * 10500
          }))
        },
        items: reconItems,
        tab_counts: {
          withdrawals: reconWithdrawals.length,
          periods: 3
        },
        unwithdrawn_by_org: [
          {
            group_id: 101,
            group_name: LONG_MERCHANT,
            abc_available: 54642,
            llpay_available: 0,
            has_abc: true,
            has_llpay: false,
            total_available: 54642,
            share_pct: 100,
            paid_amount: 240000,
            frozen_amount: 18000,
            net_receivable: 312642,
            order_count: 1840
          },
          {
            group_id: 102,
            group_name: '杭州经纬图书有限公司',
            abc_available: 0,
            llpay_available: 0,
            has_abc: false,
            has_llpay: true,
            total_available: 0,
            share_pct: 0,
            paid_amount: 176715,
            frozen_amount: 0,
            net_receivable: 176715,
            order_count: 960
          }
        ],
        total_rows: reconItems.length
      }
    }
  }
  if (pathname === '/api/reconciliation/withdrawals') {
    return { ok: true, data: { items: reconWithdrawals, total: reconWithdrawals.length, page: 1, page_size: 20 } }
  }
  if (/^\/api\/reconciliation\/groups\/\d+$/.test(pathname)) {
    return {
      ok: true,
      data: {
        as_of: '2026-12-30 11:00:00',
        summary: reconItems[0],
        withdrawals: { items: reconWithdrawals, total: reconWithdrawals.length, page: 1, page_size: 20 }
      }
    }
  }
  if (pathname === '/api/reconciliation/periods') {
    const periodItems = [
      {
        period_key: '2026 秋季',
        period_label: '2026 秋季',
        group_id: 101,
        group_name: LONG_MERCHANT,
        channel: 'abc',
        channel_label: '农行新版',
        order_count: 1120,
        gross_gmv: 210000,
        refund_total: 2600,
        platform_fee: 2074,
        net_receivable: 205326,
        paid_amount: 160000,
        frozen_amount: 18000,
        net_diff: 27326,
        payout_rate: 77.93,
        paid_count: 4,
        pending_count: 1
      },
      {
        period_key: '2026 春季',
        period_label: '2026 春季',
        group_id: 102,
        group_name: '杭州经纬图书有限公司',
        channel: 'llpay',
        channel_label: '连连支付',
        order_count: 960,
        gross_gmv: 180000,
        refund_total: 1500,
        platform_fee: 1785,
        net_receivable: 176715,
        paid_amount: 176715,
        frozen_amount: 0,
        net_diff: 0,
        payout_rate: 100,
        paid_count: 4,
        pending_count: 0
      }
    ]
    return {
      ok: true,
      data: {
        as_of: '2026-12-30 11:00:00',
        granularity: 'semester',
        scope_label: '按发生时间对照：订单按订单创建时间归属学期/年份，已结算按提款单创建时间归属（跨期提款会导致当期净差额为正或负）',
        available_periods: [
          { key: '2026 秋季', label: '2026 秋季' },
          { key: '2026 春季', label: '2026 春季' }
        ],
        period_totals: [
          {
            period_key: '2026 秋季', period_label: '2026 秋季', group_count: 1, order_count: 1120,
            gross_gmv: 210000, refund_total: 2600, platform_fee: 2074, net_receivable: 205326,
            paid_amount: 160000, frozen_amount: 18000, net_diff: 27326, payout_rate: 77.93, paid_count: 4, pending_count: 1
          },
          {
            period_key: '2026 春季', period_label: '2026 春季', group_count: 1, order_count: 960,
            gross_gmv: 180000, refund_total: 1500, platform_fee: 1785, net_receivable: 176715,
            paid_amount: 176715, frozen_amount: 0, net_diff: 0, payout_rate: 100, paid_count: 4, pending_count: 0
          }
        ],
        kpi: {
          gross_gmv: 390000, net_receivable: 382041, paid_amount: 336715,
          frozen_amount: 18000, net_diff: 27326, order_count: 2080, payout_rate: 88.14
        },
        items: periodItems,
        total_rows: periodItems.length
      }
    }
  }
  console.warn('[mock_fixtures] 未显式 mock 路由:', method, pathname)
  return { ok: true, data: {} }
}
