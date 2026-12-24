from kombu.utils import symbol_by_name
from rest_framework import viewsets
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.routers import DefaultRouter
from rest_framework.views import APIView
from job_service.filters import CustomFilterBackend
from job_service.thread_local_utilities import thread_context

class CustomSearchFilter(SearchFilter):
    def get_search_terms(self, request):
        params=request.query_params.get(self.search_param, "")
        params=params.replace("\x00","")
        return [term for term in params.split(",") if term]

class APIFilterMixin:
    search_fields=tuple()
    filter_backends=(OrderingFilter,CustomSearchFilter,CustomFilterBackend)

class OptionsPermissionsSkipMixin:
    def check_permissions(self,request):
        if request.method=="OPTIONS":
            return True
        super().check_permissions(request)

    def check_object_permissions(self,request,obj):
        if request.method=="OPTIONS":
            return True
        super().check_object_permissions(request,obj)

class DispatchUserThreadLocalMixin:
    def dispatch(self,request,*args,**kwargs):
        self.args=args
        self.kwargs=kwargs
        request=self.initialize_request(request,*args,**kwargs)
        self.request=request
        self.headers=self.default_response_headers
        user=None
        tenant=None

        try:
            self.initial(request,*args,**kwargs)
            user = getattr(request,"user",None)
            tenant = getattr(request,"tenant",None)

            if request.method.lower() in self.http_method_names:
                handler=getattr(
                    self,
                    request.method.lower(),
                    self.http_method_not_allowed
                )
            else:
                handler=self.http_method_not_allowed

            with thread_context("user",user):
                with thread_context("request",request):
                    with thread_context("tenant",tenant):
                        response = handler(request,*args,**kwargs)
        except Exception as exc:
            with thread_context("user",user):
                with thread_context("request",request):
                    with thread_context("tenant",tenant):
                        response = self.handle_exception(exc)

        with thread_context("user",user):
            with thread_context("request",request):
                with thread_context("tenant",tenant):
                    self.response = self.finalize_response(
                        request,
                        response,
                        *args,
                        **kwargs
                    )

        return self.response

class BaseAPIView(OptionsPermissionsSkipMixin, DispatchUserThreadLocalMixin, APIView):
    pass

class BaseAPIViewMixin(
    DispatchUserThreadLocalMixin,
    APIFilterMixin,
    OptionsPermissionsSkipMixin
):
    permission_classes=(IsAuthenticated,)
    lookup_value_regex=r"\d+"
    serializer_class=None
    filter_class=None

class BaseViewSet(
    BaseAPIViewMixin,
    viewsets.mixins.ListModelMixin,
    viewsets.mixins.CreateModelMixin,
    viewsets.mixins.RetrieveModelMixin,
    viewsets.mixins.UpdateModelMixin,
    viewsets.mixins.DestroyModelMixin,
    viewsets.GenericViewSet
):
    pass

class BaseReadOnlyViewSet(
    BaseAPIViewMixin,
    viewsets.mixins.ListModelMixin,
    viewsets.mixins.RetrieveModelMixin,
    viewsets.GenericViewSet
):
    pass

class BaseListCreateViewSet(
    BaseAPIViewMixin,
    viewsets.mixins.ListModelMixin,
    viewsets.mixins.CreateModelMixin,
    viewsets.GenericViewSet
):
    pass

class BaseRetrieveListCreateViewSet(
    BaseAPIViewMixin,
    viewsets.mixins.RetrieveModelMixin,
    viewsets.mixins.ListModelMixin,
    viewsets.mixins.CreateModelMixin,
    viewsets.GenericViewSet
):
    pass

class CustomDefaultRouter(DefaultRouter):
    def extend(self, router: str):
        self.registry.extend(symbol_by_name(router).registry)
        return self