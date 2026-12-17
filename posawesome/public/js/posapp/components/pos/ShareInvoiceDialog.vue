<template>
  <v-dialog v-model="dialog" max-width="640" persistent>
    <v-card>
      <v-card-title class="primary white--text py-3">
        <v-icon left dark>mdi-share-variant</v-icon>
        <span class="text-h6">{{ __('Compartir Factura') }}</span>
        <v-spacer></v-spacer>
        <v-btn icon dark @click="close_dialog">
          <v-icon>mdi-close</v-icon>
        </v-btn>
      </v-card-title>

      <v-card-text class="pt-4">
        <v-row dense>
          <v-col cols="12">
            <v-autocomplete
              v-model="selected_invoice"
              :items="invoices"
              item-value="name"
              :item-text="format_invoice_label"
              :label="__('Factura a compartir')"
              :loading="loading_invoices"
              :search-input.sync="invoice_search"
              outlined
              dense
              hide-details="auto"
              prepend-inner-icon="mdi-receipt"
              @change="load_share_details"
            >
              <template v-slot:item="{ item }">
                <v-list-item-content>
                  <v-list-item-title class="font-weight-medium">
                    {{ item.name }}
                    <v-chip v-if="item.is_return" x-small color="orange" dark class="ml-1">NC</v-chip>
                  </v-list-item-title>
                  <v-list-item-subtitle>
                    {{ item.customer_name }} · {{ item.posting_date }} · {{ format_money(item.grand_total, item.currency) }}
                  </v-list-item-subtitle>
                </v-list-item-content>
              </template>
            </v-autocomplete>
          </v-col>

          <v-col cols="12" v-if="loading_details" class="text-center py-4">
            <v-progress-circular indeterminate color="primary" size="28"></v-progress-circular>
            <div class="caption grey--text mt-2">{{ __('Cargando enlace y datos de envío...') }}</div>
          </v-col>

          <template v-else-if="selected_invoice && share_data">
            <v-col cols="12" sm="6" class="mt-2">
              <v-select
                v-model="print_format"
                :items="print_formats"
                :label="__('Formato de Impresión')"
                outlined
                dense
                hide-details="auto"
                @change="rebuild_share_url"
              ></v-select>
            </v-col>

            <v-col cols="12" sm="6" class="mt-2">
              <v-text-field
                v-model="phone"
                :label="__('Teléfono WhatsApp (ej. 50499999999)')"
                outlined
                dense
                hide-details="auto"
                prepend-inner-icon="mdi-whatsapp"
              ></v-text-field>
            </v-col>

            <v-col cols="12" class="mt-2">
              <v-text-field
                :value="share_url"
                :label="__('Enlace corto PDF')"
                outlined
                dense
                readonly
                hide-details="auto"
                prepend-inner-icon="mdi-link-variant"
                append-icon="mdi-content-copy"
                @click:append="copy_link"
              ></v-text-field>
            </v-col>

            <v-col cols="12" class="mt-2">
              <v-textarea
                v-model="message"
                :label="__('Mensaje para WhatsApp')"
                outlined
                dense
                rows="3"
                auto-grow
                hide-details="auto"
              ></v-textarea>
            </v-col>
          </template>

          <v-col cols="12" v-else-if="!loading_invoices && !invoices.length" class="text-center py-4 grey--text">
            {{ __('No se encontraron facturas emitidas recientes.') }}
          </v-col>
        </v-row>
      </v-card-text>

      <v-divider></v-divider>

      <v-card-actions class="pa-3">
        <v-btn text color="grey darken-1" @click="close_dialog">
          {{ __('Cerrar') }}
        </v-btn>
        <v-spacer></v-spacer>
        <v-btn
          outlined
          color="primary"
          :disabled="!share_url"
          @click="open_pdf"
          class="mr-2"
        >
          <v-icon left small>mdi-file-pdf-box</v-icon>
          {{ __('Ver PDF') }}
        </v-btn>
        <v-btn
          outlined
          color="teal darken-1"
          :disabled="!share_url"
          @click="copy_link"
          class="mr-2"
        >
          <v-icon left small>mdi-content-copy</v-icon>
          {{ __('Copiar') }}
        </v-btn>
        <v-btn
          color="green darken-1"
          dark
          :disabled="!share_url"
          @click="send_whatsapp"
        >
          <v-icon left small>mdi-whatsapp</v-icon>
          {{ __('WhatsApp') }}
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script>
import { evntBus } from '../../bus';

export default {
  data() {
    return {
      dialog: false,
      pos_profile: null,
      last_invoice: '',
      invoices: [],
      selected_invoice: '',
      invoice_search: '',
      loading_invoices: false,
      loading_details: false,
      share_data: null,
      print_formats: [],
      print_format: '',
      phone: '',
      share_url: '',
      message: '',
      _search_timer: null,
    };
  },

  watch: {
    invoice_search(val) {
      if (!this.dialog) return;
      if (this._search_timer) clearTimeout(this._search_timer);
      this._search_timer = setTimeout(() => {
        this.fetch_recent_invoices(val || '', false);
      }, 300);
    },
  },

  methods: {
    format_money(val, currency) {
      try {
        return format_currency(flt(val || 0), currency || 'HNL');
      } catch (e) {
        return `${currency || 'HNL'} ${flt(val || 0).toFixed(2)}`;
      }
    },

    format_invoice_label(item) {
      if (!item) return '';
      return `${item.name} — ${item.customer_name || item.customer || ''}`;
    },

    close_dialog() {
      this.dialog = false;
    },

    open_dialog(preselected_invoice) {
      this.dialog = true;
      this.share_data = null;
      this.share_url = '';
      this.message = '';
      this.phone = '';
      const target = preselected_invoice || this.last_invoice || '';
      this.fetch_recent_invoices('', true, target);
    },

    fetch_recent_invoices(search_term, auto_select, preferred_invoice) {
      this.loading_invoices = true;
      frappe.call({
        method: 'posawesome.posawesome.api.posapp.get_recent_pos_invoices',
        args: {
          company: this.pos_profile ? this.pos_profile.company : '',
          pos_profile: this.pos_profile ? this.pos_profile.name : '',
          search_term: search_term || '',
          limit: 20,
        },
        callback: (r) => {
          this.loading_invoices = false;
          this.invoices = r.message || [];
          if (auto_select) {
            if (preferred_invoice && this.invoices.some((i) => i.name === preferred_invoice)) {
              this.selected_invoice = preferred_invoice;
            } else if (preferred_invoice) {
              this.selected_invoice = preferred_invoice;
            } else if (this.invoices.length) {
              this.selected_invoice = this.invoices[0].name;
            } else {
              this.selected_invoice = '';
            }
            if (this.selected_invoice) {
              this.load_share_details();
            }
          }
        },
        error: () => {
          this.loading_invoices = false;
        },
      });
    },

    load_share_details() {
      if (!this.selected_invoice) {
        this.share_data = null;
        this.share_url = '';
        return;
      }
      this.loading_details = true;
      frappe.call({
        method: 'erpnext.accounts.doctype.sales_invoice.share_invoice.get_share_details',
        args: {
          doctype: 'Sales Invoice',
          name: this.selected_invoice,
        },
        callback: (r) => {
          this.loading_details = false;
          if (!r.message) return;
          this.share_data = r.message;
          const pos_pf = this.pos_profile
            ? (this.pos_profile.print_format_for_online || this.pos_profile.print_format || '')
            : '';
          const formats = Array.isArray(r.message.print_formats) ? r.message.print_formats.slice() : [];
          if (pos_pf && formats.indexOf(pos_pf) === -1) {
            formats.unshift(pos_pf);
          }
          this.print_formats = formats;
          this.print_format = pos_pf || r.message.default_print_format || (formats[0] || 'Standard');
          this.phone = r.message.phone || r.message.mobile_no || '';
          this.rebuild_share_url(true);
        },
        error: () => {
          this.loading_details = false;
          evntBus.$emit('show_mesage', {
            text: __('No se pudo obtener el enlace de la factura'),
            color: 'error',
          });
        },
      });
    },

    rebuild_share_url(reset_message) {
      if (!this.share_data || !this.selected_invoice) return;
      const base_url = frappe.urllib.get_base_url();
      const key = this.share_data.key || '';
      const default_pf = this.share_data.default_print_format || '';
      let url = this.share_data.share_url || '';

      if (key) {
        url = `${base_url}/f/${encodeURIComponent(this.selected_invoice)}/${encodeURIComponent(key)}`;
        if (this.print_format && this.print_format !== default_pf) {
          url += `?format=${encodeURIComponent(this.print_format)}`;
        }
      }

      const old_url = this.share_url;
      this.share_url = url;

      if (reset_message || !this.message) {
        const cust = this.share_data.customer_name || '';
        const amt = this.share_data.formatted_total || '';
        this.message = `Hola${cust ? ' ' + cust : ''}, adjunto el enlace de su factura ${this.selected_invoice}${amt ? ' por ' + amt : ''}:\n${url}`;
      } else if (old_url && this.message.indexOf(old_url) !== -1) {
        this.message = this.message.split(old_url).join(url);
      }
    },

    normalize_phone(raw) {
      let digits = String(raw || '').replace(/[^0-9]/g, '');
      if (digits.length === 8) {
        digits = '504' + digits;
      }
      return digits;
    },

    send_whatsapp() {
      if (!this.share_url) return;
      const digits = this.normalize_phone(this.phone);
      const text = encodeURIComponent(this.message || this.share_url);
      const wa_url = digits
        ? `https://wa.me/${digits}?text=${text}`
        : `https://wa.me/?text=${text}`;

      window.open(wa_url, '_blank');

      frappe.call({
        method: 'erpnext.accounts.doctype.sales_invoice.share_invoice.log_share_event',
        args: {
          doctype: 'Sales Invoice',
          name: this.selected_invoice,
          channel: 'WhatsApp (POS)',
          recipient: digits || 'Manual',
        },
      });
    },

    copy_link() {
      if (!this.share_url) return;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(this.share_url).then(() => {
          evntBus.$emit('show_mesage', {
            text: __('Enlace copiado al portapapeles'),
            color: 'success',
          });
        });
      } else {
        const el = document.createElement('textarea');
        el.value = this.share_url;
        document.body.appendChild(el);
        el.select();
        document.execCommand('copy');
        document.body.removeChild(el);
        evntBus.$emit('show_mesage', {
          text: __('Enlace copiado al portapapeles'),
          color: 'success',
        });
      }
    },

    open_pdf() {
      if (!this.share_url) return;
      window.open(this.share_url, '_blank');
    },
  },

  created() {
    this.$nextTick(() => {
      evntBus.$on('register_pos_profile', (data) => {
        this.pos_profile = data.pos_profile;
      });
      evntBus.$on('set_last_invoice', (data) => {
        this.last_invoice = data;
      });
      evntBus.$on('open_share_invoice_dialog', (invoice_name) => {
        this.open_dialog(invoice_name);
      });
    });
  },
};
</script>
