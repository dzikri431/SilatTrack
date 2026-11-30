from django.urls import path
from . import views

app_name = 'members'

urlpatterns = [
    path('', views.member_list, name='member_list'),
    path('export-excel/', views.export_member_accounts_excel, name='export_accounts_excel'),
    path('my-card/', views.my_id_card, name='my_id_card'),
    path('my-certificate/', views.my_certificate, name='my_certificate'),
    path('<uuid:user_id>/', views.member_detail, name='member_detail'),
    path('<uuid:user_id>/card/', views.member_id_card, name='id_card'),
    path('<uuid:user_id>/certificate/', views.member_certificate, name='certificate'),
    path('<uuid:user_id>/certificate/save/', views.member_certificate_save, name='certificate_save'),
    path('<uuid:user_id>/edit/', views.member_edit, name='member_edit'),
    path('<uuid:user_id>/delete/', views.member_delete, name='member_delete'),
    path('<uuid:user_id>/set-kurang-aktif/', views.set_member_kurang_aktif, name='set_member_kurang_aktif'),
    path('<uuid:user_id>/reset-face/', views.reset_face_registration, name='reset_face_registration'),
    path('delete-request/<uuid:request_id>/approve/', views.approve_delete_request, name='approve_delete_request'),
    path('transparansi-wali/', views.public_parent_portal, name='public_parent_portal'),
]
