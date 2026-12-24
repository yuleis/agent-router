package lab;

public final class Checkout {
    public record Quote(long discount, long shipping, long total) {}

    public Quote quote(long subtotal, long coupon) {
        if (subtotal < 0 || coupon < 0 || coupon > subtotal) {
            throw new IllegalArgumentException("Invalid subtotal or coupon");
        }
        long promotion = subtotal >= 20000 ? 2000 : 0;
        long discount = Math.max(promotion, coupon);
        long payable = subtotal - discount;
        long shipping = payable >= 10000 ? 0 : 800;
        return new Quote(discount, shipping, payable + shipping);
    }
}
