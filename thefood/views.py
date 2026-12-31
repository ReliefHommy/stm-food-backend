#thefood/views.py
from django.contrib.auth.decorators import login_required
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from io import BytesIO
from django.http import FileResponse, Http404
from rest_framework.permissions import IsAuthenticated
from rest_framework import viewsets, generics,permissions, status, serializers
from rest_framework.throttling import AnonRateThrottle
from rest_framework.exceptions import PermissionDenied
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import action
from .models import Product, Order, Category, StoreLocation, UserProfile,PartnerStore, Blog, Recipe, NewsletterSignup
from .serializers import ProductSerializer, OrderCreateSerializer, OrderSerializer, CategorySerializer, StoreLocationSerializer,UserProfileSerializer,StoreProfileSerializer,PartnerStorePublicSerializer, BlogSerializer, RecipeSerializer, IngredientSerializer





#download_receipt
@login_required
def download_receipt(request, order_id):
    try:
        order = Order.objects.get(id=order_id, user=request.user)
        # Alternatively, you can use:
        # order = get_object_or_404(Order, id=order_id, user=request.user)
    except Order.DoesNotExist:
        raise Http404("Order does not exist")

    #if order.user != request.user:
        #raise PermissionDenied("You do not have permission to access this receipt.")

    buffer = BytesIO()
    p = canvas.Canvas(buffer, pagesize=A4)
    #width, height = A4

    p.setFont("Helvetica-Bold", 16)
    p.drawString(100, 800 - 100, "Order Receipt")
    
    p.setFont("Helvetica", 12)
    p.drawString(100, 770, f"Order ID: {order.id}")
    p.drawString(100, 750, f"Name: {order.full_name}")
    p.drawString(100, 730, f"Phone: {order.phone}")
    p.drawString(100, 710, f"Total: {order.total_amount} kr")

    p.drawString(100, 680, "Items:")
    
    y = 660
 
    for item in order.items.all():
        p.drawString(120, y, f"{item.product.title} × {item.quantity} = {item.price_at_purchase * item.quantity} kr")
        y -= 20

    

    p.showPage()
    p.save()

    buffer.seek(0)
    return FileResponse(buffer, as_attachment=True, filename=f'receipt_order_{order.id}.pdf')



#UserProfileListView
class UserProfileListView(generics.ListAPIView):
    serializer_class = UserProfileSerializer
    permission_classes = [permissions.IsAdminUser]  # staff-only (includes superuser)

    def get_queryset(self):
        return UserProfile.objects.select_related("user").all().order_by("-id")
    


class StoreProfileListView(generics.ListAPIView):
    serializer_class = StoreProfileSerializer
    permission_classes = [permissions.IsAdminUser]  # staff/superuser only

    def get_queryset(self):
        return PartnerStore.objects.select_related("user").all().order_by("-id")


#PartnerStoreDetailView
class PartnerStoreDetailView(generics.RetrieveAPIView):
    """Public, read-only store lookup by slug (e.g. for a storefront page)."""
    queryset = PartnerStore.objects.all()
    serializer_class = PartnerStorePublicSerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = 'slug'


class PartnerStoreListView(generics.ListAPIView):
    """Public, read-only list of partner stores."""
    serializer_class = PartnerStorePublicSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        return PartnerStore.objects.all().order_by('store_name')








#ProductViewSet
class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    lookup_field ='slug'

    def get_queryset(self):
        user = self.request.user
        # Partners see their own products in the generic list
        if user.is_authenticated and getattr(user, 'is_partner', False):
            queryset = Product.objects.filter(partner_store__user=user)
        else:
            queryset = Product.objects.all()

        store_slug = self.request.query_params.get('store')
        if store_slug:
            queryset = queryset.filter(partner_store__slug=store_slug)

        category_slug = self.request.query_params.get('category')
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)

        eligible_param = self.request.query_params.get('is_subscription_eligible')
        if eligible_param is not None:
            queryset = queryset.filter(
                is_subscription_eligible=eligible_param.lower() in ('true', '1', 'yes')
            )

        return queryset
    
    def create(self, request, *args, **kwargs):
        print("📦 Incoming data:", request.data)
        print("📷 Incoming FILES:", request.FILES)
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        user = self.request.user
        if not getattr(user, 'is_partner', False):
            raise PermissionDenied("Not authorized")
        
        if not hasattr(user, 'partner_store'):
            raise PermissionDenied("Partner store not found for user.")
       
        serializer.save(partner_store=user.partner_store)
        
    def perform_update(self, serializer):
        obj = self.get_object()
        user = self.request.user
        if user.is_partner and getattr(obj.partner_store, "user_id", None) != user.id:
            raise PermissionDenied("Not allowed to modify this product.")
        serializer.save()

    def perform_destroy(self, instance):
        user = self.request.user
        if user.is_partner and instance.partner_store.user_id != user.id:
            raise PermissionDenied("You are not allowed to delete this product.")
        instance.delete()
    

class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only API for categories accessible via slug lookup."""
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = 'slug'


class StoreLocationViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only API for store locations."""
    queryset = StoreLocation.objects.select_related('partner_store').all()
    serializer_class = StoreLocationSerializer
    permission_classes = [permissions.AllowAny]
    # default lookup is pk


class BlogViewSet(viewsets.ReadOnlyModelViewSet):
    """Public, read-only API for a partner store's blog posts. Supports ?store=<slug>."""
    serializer_class = BlogSerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = 'slug'

    def get_queryset(self):
        queryset = Blog.objects.select_related('author', 'related_recipe').prefetch_related('related_products').all()

        store_slug = self.request.query_params.get('store')
        if store_slug:
            queryset = queryset.filter(author__slug=store_slug)

        return queryset


class RecipeViewSet(viewsets.ReadOnlyModelViewSet):
    """Public, read-only API for recipes. Supports ?store=<slug>."""
    serializer_class = RecipeSerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = 'slug'

    def get_queryset(self):
        queryset = (
            Recipe.objects.select_related('author')
            .prefetch_related('products__store_location', 'recipe_ingredients__ingredient')
            .all()
        )

        store_slug = self.request.query_params.get('store')
        if store_slug:
            queryset = queryset.filter(author__slug=store_slug)

        return queryset

    @action(detail=True, url_path='where-to-buy')
    def where_to_buy(self, request, slug=None):
        """For each ingredient in this recipe, list the available products that sell it.

        Essential ingredients come first, then those hard to find in Sweden.
        """
        recipe = self.get_object()
        recipe_ingredients = recipe.recipe_ingredients.select_related('ingredient').order_by(
            '-is_essential', '-ingredient__hard_to_find_in_sweden', 'ingredient__name_sv'
        )
        data = [
            {
                'ingredient': IngredientSerializer(ri.ingredient).data,
                'quantity': ri.quantity,
                'is_essential': ri.is_essential,
                'products': ProductSerializer(
                    ri.ingredient.products.filter(is_available=True).select_related(
                        'partner_store', 'category', 'store_location'
                    ),
                    many=True,
                ).data,
            }
            for ri in recipe_ingredients
        ]
        return Response(data)


#VendorProductListCreateView
class VendorProductListCreateView(APIView):
    """Vendor-only list/create."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if not getattr(request.user, 'is_partner', False):
            return Response({"detail": "Not authorized"}, status=status.HTTP_403_FORBIDDEN)

        products = Product.objects.filter(partner_store=request.user.partner_store)
        return Response(ProductSerializer(products, many=True).data)

    def post(self, request):
        if not getattr(request.user, 'is_partner', False):
            return Response({"detail": "Not authorized"}, status=status.HTTP_403_FORBIDDEN)

        serializer = ProductSerializer(data=request.data)
        if serializer.is_valid():
            product = serializer.save(partner_store=request.user.partner_store)
            return Response(ProductSerializer(product).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
#OrderViewSet    
class OrderViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = OrderCreateSerializer
    queryset = Order.objects.all()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)

        if not serializer.is_valid():
            print("🛑 Order Validation Errors:", serializer.errors)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        self.perform_create(serializer)
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    
#OrderCreateView
class OrderCreateAPIView(generics.CreateAPIView):
    queryset = Order.objects.all()
    serializer_class = OrderCreateSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        return response  # ✅ Automatically includes serialized data
    

#UserOrderListView
class OrderListAPIView(APIView):
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user

        orders = Order.objects.filter(user=user)
        serializer = OrderSerializer(orders, many=True)

        return Response(serializer.data)
#OrderDetailView
class OrderDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        # TODO: real vendor-scoped order visibility (Order has no `store`
        # field yet) is a future need, not solved here.
        try:
            order = Order.objects.get(pk=pk, user=request.user)
            serializer = OrderSerializer(order)
            return Response(serializer.data)
        except Order.DoesNotExist:
            return Response({'detail': 'Order not found'}, status=404)
        


        

#newsletter signup (landing-page "Notify Me" form)
class NewsletterSignupThrottle(AnonRateThrottle):
    # Public, unauthenticated endpoint: cap signups per client IP.
    rate = '5/hour'


class NewsletterSignupView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [NewsletterSignupThrottle]

    def post(self, request):
        field = serializers.EmailField(max_length=254)
        try:
            email = field.run_validation(request.data.get('email')).strip().lower()
        except serializers.ValidationError:
            return Response({'email': ['Enter a valid email address.']}, status=status.HTTP_400_BAD_REQUEST)

        # Same response whether new or already subscribed, so the endpoint
        # can't be used to check which emails are on the list.
        NewsletterSignup.objects.get_or_create(email=email)
        return Response({'detail': 'Subscribed.'}, status=status.HTTP_201_CREATED)
