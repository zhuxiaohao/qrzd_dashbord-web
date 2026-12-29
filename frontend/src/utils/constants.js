/** 运营异常名单跟进状态文案与筛选选项（全站统一单一来源） */
export const FOLLOWUP_LABELS = {
  pending: '待跟进',
  following: '跟进中',
  recovered: '已恢复',
  churned: '确认流失'
}

export const FOLLOWUP_FILTERS = [
  { key: 'all', label: '全部' },
  { key: 'pending', label: '待跟进' },
  { key: 'following', label: '跟进中' },
  { key: 'recovered', label: '已恢复' },
  { key: 'churned', label: '确认流失' }
]
