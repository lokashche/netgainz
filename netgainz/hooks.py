app_name = "netgainz"
app_title = "Net Gainz"
app_publisher = "Quantslate Solutions"
app_description = "Gym Accounting Application"
app_email = "lokash@quantslate.com"
app_license = "agpl-3.0"

# Apps
# ------------------

# Org-qualified ON PURPOSE. A bare name sends frappe's installer to GitHub at
# install time (`parse_app_name` -> `find_org`), probing github.com/frappe/<name>
# and github.com/erpnext/<name>. Neither exists for india_compliance — it lives
# under resilient-tech — so the install depends on an HTTP call that cannot
# succeed, and site creation dies with a bare `InvalidRemoteException`. An
# org-qualified entry is parsed locally and never touches the network; frappe uses
# only the part after the slash as the app name, which is why the underscore
# spelling (the app) is right here rather than the hyphen (the repo).
required_apps = ["frappe/erpnext", "resilient-tech/india_compliance"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "netgainz",
# 		"logo": "/assets/netgainz/logo.png",
# 		"title": "Net Gainz",
# 		"route": "/netgainz",
# 		"has_permission": "netgainz.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/netgainz/css/netgainz.css"
# app_include_js = "/assets/netgainz/js/netgainz.js"

# include js, css files in header of web template
# web_include_css = "/assets/netgainz/css/netgainz.css"
# web_include_js = "/assets/netgainz/js/netgainz.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "netgainz/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "netgainz/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "netgainz.utils.jinja_methods",
# 	"filters": "netgainz.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "netgainz.install.before_install"
after_install = [
	"netgainz.net_gainz.profit_first.seed.after_install",
	# OP-5: install the starter assessment-metric library so a new gym has
	# something to measure on day one (idempotent; the gym edits it freely).
	"netgainz.net_gainz.operations.assessments.after_install",
	# Stage 7 WP-8: create the Gym Owner / Gym Staff roles and grant the owner
	# read access to the ERPNext documents the engine creates for them.
	"netgainz.net_gainz.permissions.apply_permission_matrix",
	# TL-1: number Customers instead of naming them after the member. Left to
	# ERPNext's default, two members with the same name collide and the second is
	# LOST during an import. No tenant should have to know that, let alone set it.
	"netgainz.net_gainz.accounting.provisioning.after_install",
	# Stage 12.2: the mark on a loaded-history invoice; every income read names it.
	"netgainz.net_gainz.loader.history_books.ensure_invoice_mark",
	# The number an invoice had before the owner renumbered it.
	"netgainz.net_gainz.operations.renumbering.ensure_earlier_number",
]

# Uninstallation
# ------------

# before_uninstall = "netgainz.uninstall.before_uninstall"
# after_uninstall = "netgainz.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "netgainz.utils.before_app_install"
# after_app_install = "netgainz.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "netgainz.utils.before_app_uninstall"
# after_app_uninstall = "netgainz.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "netgainz.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# OP-3 (ADR-0008 §4): a spent free trial must not steer billing. Upstream gives
# trial_period_end + 1 priority over an explicitly requested period date forever,
# which silently stops renewals for every ex-trial subscription after its first
# paid cycle (traced 2026-08-12). See accounting/subscription_override.py.
override_doctype_class = {
	"Subscription": "netgainz.net_gainz.accounting.subscription_override.NetGainzSubscription",
}

# Document Events
# ---------------
# Hook on document methods and events

# Stage 7 WP-2: provision ERPNext masters from NetGainz records. on_update fires
# on insert AND every edit; the handlers are idempotent and best-effort (they
# skip, never block the save, when a prerequisite is missing).
doc_events = {
	"Member": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
		"on_update": "netgainz.net_gainz.accounting.provisioning.on_member_update",
	},
	"Membership": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
		"after_insert": "netgainz.net_gainz.accounting.billing.on_membership_insert",
	},
	"Membership Plan": {
		"on_update": "netgainz.net_gainz.accounting.provisioning.on_plan_update",
	},
	"Expense": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Member Check-in": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Enquiry": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Membership Freeze": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Session Pack": {
		"on_update": "netgainz.net_gainz.operations.packs.on_pack_update",
	},
	"Pack Purchase": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Pack Session Use": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	# Stage 10.2: classes run at a branch; a class takes its timetable's, a booking
	# its class's.
	"Session Schedule": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Session": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Session Booking": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Day Pass": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	# Turf T-1: a facility (turf, court, lane ...) belongs to a branch and gets its
	# sellable Item silently, like a pack; a booking takes its facility's branch.
	"Facility": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
		"on_update": "netgainz.net_gainz.operations.bookings.on_facility_update",
	},
	"Facility Booking": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	# The shop: a product gets its sellable (non-stock) Item silently; every sale,
	# delivery, count and stock-log line belongs to a branch.
	"Shop Product": {
		"on_update": "netgainz.net_gainz.operations.shop.on_product_update",
	},
	"Shop Stock Entry": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Shop Sale": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Shop Purchase": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Shop Count": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	# Goods held in stock: the ERPNext stock Item behind each is made silently.
	"Goods Item": {
		"on_update": "netgainz.net_gainz.operations.goods.on_goods_update",
	},
	"Customer Order": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	# The equipment register: an item, and each service or repair on it, is at a branch.
	"Equipment": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Equipment Service": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Fitness Assessment": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Member Metric Target": {
		"before_insert": "netgainz.net_gainz.accounting.branch.stamp_default_branch",
	},
	"Sales Invoice": {
		# The number, when the owner has set how invoices are numbered.
		"autoname": "netgainz.net_gainz.operations.numbering.name_sales_invoice",
		# WP-10.3: the native Subscription hardcodes a single 100% payment_schedule
		# row and cannot carry a payment_terms_template, so installments have to be
		# applied to the invoice it generates: attach the template before validate,
		# then restate the amounts as clean numbers (D6) after.
		"before_validate": "netgainz.net_gainz.accounting.billing.on_sales_invoice_before_validate",
		"validate": "netgainz.net_gainz.accounting.billing.on_sales_invoice_validate",
		# Keep a membership's current_sales_invoice pointed at the latest period the
		# native Process Subscription scheduler bills (so renewals collect correctly).
		"on_submit": "netgainz.net_gainz.accounting.billing.on_sales_invoice_submit",
	},
	# Web push: every in-app reminder also nudges the phones of the person it is for
	# (an empty push, queued after the commit; never blocks the reminder being saved).
	"Notification Log": {
		"after_insert": "netgainz.net_gainz.push.on_notification_log",
	},
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	"daily": [
		# Auto-create a draft Profit First sweep on configured allocation days
		# (idempotent; posting still requires manual approval).
		"netgainz.net_gainz.profit_first.schedule.create_scheduled_sweeps",
		# Raise an in-app reminder for memberships due for renewal
		# (idempotent; read-only/notify-only — no email or SMS).
		"netgainz.net_gainz.operations.renewals.notify_due_renewals",
		# Auto-create the upcoming sessions for each active recurring Class Schedule
		# (idempotent; opt-out via the class_auto_generate setting).
		"netgainz.net_gainz.doctype.session_schedule.session_schedule.generate_scheduled_classes",
		# OP-1: raise an in-app churn-risk alert for active members not seen at the
		# gym within the absence window (idempotent; notify-only).
		"netgainz.net_gainz.operations.checkin.notify_absences",
		# OP-2: raise an in-app reminder for enquiry follow-ups due today or
		# overdue (idempotent; notify-only).
		"netgainz.net_gainz.operations.enquiries.notify_followups",
		# OP-4: raise an in-app alert for session packs expiring or nearly used
		# up (idempotent; notify-only).
		"netgainz.net_gainz.operations.packs.notify_pack_alerts",
		# OP-5: raise an in-app reminder for members whose re-assessment is due
		# or overdue (idempotent; notify-only).
		"netgainz.net_gainz.operations.assessments.notify_assessments_due",
		# Money owed. Five daily reminders existed before this one and not one of
		# them was about being paid -- the gym was told to chase a member who had
		# stopped coming, but not one who had missed an instalment.
		"netgainz.net_gainz.accounting.collections.notify_dues",
		# Expenses the owner marked as repeating. Raised as DRAFTS - rent is the same
		# every month but electricity is not, so a repeat that posts itself would be
		# worse than one that does nothing.
		"netgainz.net_gainz.accounting.recurring.generate_recurring_expenses",
		# Equipment whose service is due or overdue, or whose warranty is about to
		# end (idempotent; notify-only; opt-out via equipment_reminders_enabled).
		"netgainz.net_gainz.operations.equipment.notify_equipment_due",
	],
}

# Testing
# -------

# Run ERPNext's test setup (creates the test Company + standard records such as
# the "Transit" Warehouse Type) before NetGainz tests, since `run-tests --app
# netgainz` only fires this app's before_tests hook.
before_tests = "netgainz.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "netgainz.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "netgainz.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["netgainz.utils.before_request"]
# after_request = ["netgainz.utils.after_request"]

# Job Events
# ----------
# before_job = ["netgainz.utils.before_job"]
# after_job = ["netgainz.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# Sales, Purchases and Accountant logins reach the app's own actions only.
auth_hooks = ["netgainz.net_gainz.permissions.confine_staff"]

# auth_hooks = [
# 	"netgainz.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []
