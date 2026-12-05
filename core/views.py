from catalog.views import ticket_list


def home(request):
    return ticket_list(request)
