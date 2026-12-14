import { reactive, ref } from 'vue'
import { useMessage } from 'naive-ui'
import { qs, request } from '../api'

export function useTable(path, filters = {}, { pageSize = 20, sort = null } = {}) {
  const message = useMessage()
  const rows = ref([])
  const extra = ref({})
  const loading = ref(false)
  const sortKey = ref(sort)
  const pagination = reactive({
    page: 1,
    pageSize,
    itemCount: 0,
    showSizePicker: true,
    pageSizes: [20, 50, 100],
    prefix: ({ itemCount }) => `共 ${itemCount} 条`,
  })

  function params() {
    return { ...filters, sort: sortKey.value, page: pagination.page, page_size: pagination.pageSize }
  }

  let latestLoad = 0
  async function load() {
    const currentLoad = ++latestLoad
    loading.value = true
    try {
      const data = await request(`${typeof path === 'function' ? path() : path}${qs(params())}`)
      if (currentLoad !== latestLoad) return
      const { items, total, ...rest } = data
      rows.value = items || []
      pagination.itemCount = total ?? rows.value.length
      extra.value = rest
    } catch (error) {
      if (currentLoad === latestLoad) message.error(error.message)
    } finally {
      if (currentLoad === latestLoad) loading.value = false
    }
  }

  function search() {
    pagination.page = 1
    return load()
  }

  function onPage(page) {
    pagination.page = page
    load()
  }

  function onPageSize(size) {
    pagination.pageSize = size
    pagination.page = 1
    load()
  }

  function onSort(value) {
    sortKey.value = value
    pagination.page = 1
    load()
  }

  return { rows, extra, loading, pagination, sortKey, load, search, onPage, onPageSize, onSort, params }
}
