package lab;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class CheckoutTest {
    private final Checkout checkout = new Checkout();

    @Test void freeShippingAtThreshold() {
        assertEquals(new Checkout.Quote(0, 0, 10000), checkout.quote(10000, 0));
    }

    @Test void shippingUsesDiscountedAmount() {
        assertEquals(new Checkout.Quote(500, 800, 9500 + 800), checkout.quote(10000, 500));
        assertEquals(new Checkout.Quote(2000, 800, 9800), checkout.quote(11000, 2000));
    }

    @Test void promotionAppliesOnceAtOrAboveThreshold() {
        assertEquals(new Checkout.Quote(0, 0, 19999), checkout.quote(19999, 0));
        assertEquals(new Checkout.Quote(2000, 0, 18000), checkout.quote(20000, 0));
        assertEquals(new Checkout.Quote(2000, 0, 38000), checkout.quote(40000, 0));
    }

    @Test void bestDiscountWinsWithoutStacking() {
        assertEquals(new Checkout.Quote(2000, 0, 18000), checkout.quote(20000, 500));
        assertEquals(new Checkout.Quote(2000, 0, 18000), checkout.quote(20000, 2000));
        assertEquals(new Checkout.Quote(2500, 0, 17500), checkout.quote(20000, 2500));
        assertEquals(new Checkout.Quote(11000, 800, 9800), checkout.quote(20000, 11000));
    }

    @Test void rejectNegativeSubtotal() {
        assertThrows(IllegalArgumentException.class, () -> checkout.quote(-1, 0));
    }

    @Test void rejectNegativeCoupon() {
        assertThrows(IllegalArgumentException.class, () -> checkout.quote(100, -1));
    }

    @Test void rejectExcessCoupon() {
        assertThrows(IllegalArgumentException.class, () -> checkout.quote(100, 101));
    }
}
