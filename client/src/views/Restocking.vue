<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency } from '../utils/currency'

const { t, currentCurrency, currentLocale } = useI18n()

const loading = ref(true)
const error = ref(null)
const submitting = ref(false)
const submitError = ref(null)
const successMessage = ref(null)

// Shortfall items with editable selection state
const rows = ref([])
const budget = ref(0)

const money = (amount) => formatCurrency(amount, currentCurrency.value)
const round2 = (n) => Math.round(n * 100) / 100

const totalShortfallCost = computed(() =>
  round2(rows.value.reduce((sum, r) => sum + r.shortfall * r.unit_cost, 0))
)

// Step keeps the slider usable regardless of catalog size
const sliderStep = computed(() => (totalShortfallCost.value > 20000 ? 100 : 10))

const lineCost = (row) => round2((Number(row.quantity) || 0) * row.unit_cost)

const selectedRows = computed(() => rows.value.filter(r => r.selected))
const selectedTotal = computed(() => round2(selectedRows.value.reduce((sum, r) => sum + lineCost(r), 0)))
const remaining = computed(() => round2(budget.value - selectedTotal.value))
const orderLeadTime = computed(() =>
  selectedRows.value.reduce((max, r) => Math.max(max, r.lead_time_days), 0)
)

const hasInvalidQuantity = computed(() =>
  selectedRows.value.some(r => !Number.isInteger(r.quantity) || r.quantity <= 0)
)
const canPlaceOrder = computed(() =>
  !submitting.value &&
  selectedRows.value.length > 0 &&
  !hasInvalidQuantity.value &&
  selectedTotal.value <= budget.value
)

// Greedy fill: largest shortfall first; the item that exhausts the budget gets a partial whole-unit quantity
const applyRecommendations = () => {
  let left = budget.value
  let exhausted = false
  for (const row of rows.value) {
    row.selected = false
    row.quantity = row.shortfall
    if (exhausted) continue
    const fullCost = row.shortfall * row.unit_cost
    if (fullCost <= left) {
      row.selected = true
      left = round2(left - fullCost)
    } else {
      const partial = Math.floor(left / row.unit_cost)
      if (partial > 0) {
        row.selected = true
        row.quantity = partial
      }
      exhausted = true
    }
  }
}

const loadData = async () => {
  try {
    loading.value = true
    error.value = null
    const forecasts = await api.getDemandForecasts()
    rows.value = forecasts
      .map(f => ({
        sku: f.item_sku,
        name: f.item_name,
        shortfall: f.forecasted_demand - f.quantity_on_hand,
        unit_cost: f.unit_cost,
        lead_time_days: f.lead_time_days,
        selected: false,
        quantity: 0
      }))
      .filter(r => r.shortfall > 0)
      .sort((a, b) => b.shortfall - a.shortfall)
    // Default to a budget covering half of all shortfalls
    budget.value = Math.round(totalShortfallCost.value / 2 / sliderStep.value) * sliderStep.value
    applyRecommendations()
  } catch (err) {
    error.value = t('restocking.loadFailed') + ': ' + err.message
    console.error('Load error:', err)
  } finally {
    loading.value = false
  }
}

// Slider changes recompute recommendations (manual edits are discarded)
watch(budget, () => applyRecommendations())

const formatDate = (iso) => {
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  return d.toLocaleDateString(currentLocale.value === 'ja' ? 'ja-JP' : 'en-US', {
    year: 'numeric', month: 'short', day: 'numeric'
  })
}

const placeOrder = async () => {
  if (!canPlaceOrder.value) return
  submitting.value = true
  submitError.value = null
  successMessage.value = null
  try {
    const order = await api.createRestockOrder({
      items: selectedRows.value.map(r => ({
        sku: r.sku,
        name: r.name,
        quantity: r.quantity,
        unit_cost: r.unit_cost,
        lead_time_days: r.lead_time_days
      })),
      budget: budget.value
    })
    successMessage.value = t('restocking.success', {
      orderNumber: order.order_number,
      date: formatDate(order.expected_delivery)
    })
    // Reset selection after a successful order
    rows.value.forEach(r => {
      r.selected = false
      r.quantity = r.shortfall
    })
  } catch (err) {
    submitError.value = err.response?.data?.detail || t('restocking.failed')
    console.error('Order error:', err)
  } finally {
    submitting.value = false
  }
}

onMounted(loadData)
</script>

<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.budget') }}</div>
          <div class="stat-value">{{ money(budget) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.selectedTotal') }}</div>
          <div class="stat-value">{{ money(selectedTotal) }}</div>
        </div>
        <div :class="['stat-card', remaining < 0 ? 'danger' : 'success']">
          <div class="stat-label">{{ t('restocking.remaining') }}</div>
          <div class="stat-value">{{ money(remaining) }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('restocking.leadTime') }}</div>
          <div class="stat-value">{{ t('restocking.days', { count: orderLeadTime }) }}</div>
        </div>
      </div>

      <div class="card">
        <div class="slider-block">
          <label for="budget-slider" class="slider-label">{{ t('restocking.budgetSlider') }}</label>
          <input
            id="budget-slider"
            v-model.number="budget"
            type="range"
            min="0"
            :max="totalShortfallCost"
            :step="sliderStep"
            class="budget-slider"
          />
          <span class="slider-readout" data-testid="budget-readout">{{ money(budget) }}</span>
        </div>
      </div>

      <div v-if="successMessage" class="notice notice-success" role="status">{{ successMessage }}</div>
      <div v-if="submitError" class="notice notice-error" role="alert">{{ submitError }}</div>

      <div class="card">
        <div v-if="rows.length === 0" class="empty-state">{{ t('restocking.noShortfalls') }}</div>
        <div v-else class="table-container">
          <table class="restock-table">
            <thead>
              <tr>
                <th class="col-check">{{ t('restocking.table.select') }}</th>
                <th>{{ t('restocking.table.item') }}</th>
                <th class="num">{{ t('restocking.table.shortfall') }}</th>
                <th class="num">{{ t('restocking.table.unitCost') }}</th>
                <th class="num">{{ t('restocking.table.leadTime') }}</th>
                <th class="num">{{ t('restocking.table.quantity') }}</th>
                <th class="num">{{ t('restocking.table.lineCost') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in rows" :key="row.sku" :class="{ dimmed: !row.selected }">
                <td class="col-check">
                  <input v-model="row.selected" type="checkbox" :aria-label="row.sku" />
                </td>
                <td>
                  <strong>{{ row.sku }}</strong>
                  <div class="item-name">{{ row.name }}</div>
                </td>
                <td class="num">{{ row.shortfall }}</td>
                <td class="num">{{ money(row.unit_cost) }}</td>
                <td class="num">{{ row.lead_time_days }}</td>
                <td class="num">
                  <input
                    v-model.number="row.quantity"
                    type="number"
                    min="0"
                    step="1"
                    :class="['qty-input', { invalid: row.selected && (!Number.isInteger(row.quantity) || row.quantity <= 0) }]"
                    :aria-label="t('restocking.table.quantity') + ' ' + row.sku"
                  />
                </td>
                <td class="num">{{ money(lineCost(row)) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="actions">
          <button class="place-order" :disabled="!canPlaceOrder" @click="placeOrder">
            {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.slider-block {
  display: flex;
  align-items: center;
  gap: 1rem;
  padding: 1rem 1.25rem;
}

.slider-label {
  font-weight: 600;
  color: #0f172a;
  white-space: nowrap;
}

.budget-slider {
  flex: 1;
  -webkit-appearance: none;
  appearance: none;
  height: 6px;
  border-radius: 3px;
  background: #e2e8f0;
  outline: none;
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #0f172a;
  border: 2px solid #fff;
  box-shadow: 0 0 0 1px #64748b;
  cursor: pointer;
}

.budget-slider::-moz-range-thumb {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #0f172a;
  border: 2px solid #fff;
  box-shadow: 0 0 0 1px #64748b;
  cursor: pointer;
}

.budget-slider:focus-visible::-webkit-slider-thumb {
  box-shadow: 0 0 0 3px #94a3b8;
}

.slider-readout {
  min-width: 110px;
  text-align: right;
  font-weight: 700;
  color: #0f172a;
}

.restock-table {
  width: 100%;
}

.col-check {
  width: 70px;
  text-align: center;
}

.num {
  text-align: right;
}

.item-name {
  font-size: 0.813rem;
  color: #64748b;
}

.dimmed {
  color: #94a3b8;
}

.qty-input {
  width: 90px;
  padding: 0.375rem 0.5rem;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  text-align: right;
  color: #0f172a;
}

.qty-input.invalid {
  border-color: #ef4444;
}

.actions {
  display: flex;
  justify-content: flex-end;
  padding: 1rem 1.25rem;
}

.place-order {
  padding: 0.625rem 1.5rem;
  background: #0f172a;
  color: #fff;
  border: none;
  border-radius: 6px;
  font-weight: 600;
  cursor: pointer;
}

.place-order:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.notice {
  padding: 0.75rem 1rem;
  border-radius: 6px;
  margin-bottom: 1rem;
  border: 1px solid;
}

.notice-success {
  background: #f0fdf4;
  border-color: #86efac;
  color: #166534;
}

.notice-error {
  background: #fef2f2;
  border-color: #fca5a5;
  color: #991b1b;
}

.empty-state {
  padding: 1.5rem;
  color: #64748b;
  text-align: center;
}
</style>
